"""Controle embarcado do AGILV para Raspberry Pi 4."""

import argparse
import json
import signal
import sys
import time
from contextlib import ExitStack
from pathlib import Path

from .calibracao_imu import executar_cli_calibracao
from .configuracao import DIRECOES, PADRAO, carregar, inteiro, numero, pendencias
from .controle import Bloqueado, COMANDOS, Controle
from .hardware import Encoder, Garra, Mpu6050, PonteH, Ultrassons, abrir_gpio, distancias


AJUDA = """w avança, a/d giram, s recua com supervisão
abrir, fechar, pegar (bloco alinhado), soltar
t w / t a / t d transportam em passos supervisionados, com frente fora da proteção
status, parar, ajuda, sair (Ctrl+C também sai)"""


def argumentos(argv):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--config", type=Path, default=PADRAO, help="Caminho para agv.json.")
    comandos = cli.add_subparsers(dest="comando", required=True)
    comandos.add_parser("checar", help="Valida a configuração sem abrir GPIO.")
    comandos.add_parser("operar", help="Abre o controle interativo com os três ultrassons.")

    sensores = comandos.add_parser("sensores", help="Exibe ultrassons, encoder e MPU-6050 em JSON.")
    sensores.add_argument("--amostras", type=int, default=0, help="Zero mantém a leitura contínua.")
    sensores.add_argument("--sem-imu", action="store_true", help="Não abre o MPU-6050.")

    motor = comandos.add_parser("teste-motor", help="Testa uma esteira com o chassi suspenso.")
    motor.add_argument("lado", choices=("esquerdo", "direito"))
    motor.add_argument("--re", action="store_true", help="Testa o sentido de marcha a ré.")
    motor.add_argument("--potencia", type=float, default=0.30)
    motor.add_argument("--duracao", type=float, default=0.18)

    servo = comandos.add_parser("teste-servo", help="Aciona um servo por vez para calibração.")
    servo.add_argument("lado", choices=("esquerdo", "direito"))
    servo.add_argument("pulso_us", type=int)

    cal_imu = comandos.add_parser("calibrar-imu", help="Auto-calibra o MPU-6050 com instruções guiadas.")
    cal_imu.add_argument("--rapido", action="store_true", help="Apenas zera o viés em repouso plano.")
    return cli.parse_args(argv)


def mostrar_sensores(ultrassons, encoder, imu, amostras):
    contagem, instante = encoder.contar(), time.monotonic()
    time.sleep(0.28)
    linhas = 0
    while not amostras or linhas < amostras:
        agora, nova_contagem = time.monotonic(), encoder.contar()
        rpm = None
        if encoder.pulsos_por_volta is not None:
            rpm = (nova_contagem - contagem) * 60 / (encoder.pulsos_por_volta * (agora - instante))
            rpm = round(rpm, 2)
        saida = {
            "ultrassons": distancias(ultrassons),
            "encoder_pulsos": nova_contagem,
            "encoder_rpm": rpm,
            "mpu6050": imu.ler() if imu is not None else None,
        }
        print(json.dumps(saida, ensure_ascii=False), flush=True)
        contagem, instante = nova_contagem, agora
        linhas += 1
        if not amostras or linhas < amostras:
            time.sleep(0.2)


def operar(controle, encoder):
    print(AJUDA)
    time.sleep(0.28)
    while True:
        try:
            comando = input("agv> ").strip().lower()
        except EOFError:
            return
        try:
            if comando == "sair":
                return
            if comando == "ajuda":
                print(AJUDA)
            elif comando == "parar":
                controle.ponte.parar()
            elif comando == "status":
                saida = {
                    "ultrassons": distancias(controle.ultrassons),
                    "encoder_pulsos": encoder.contar(),
                    "garra_comandada": controle.garra.posicao,
                }
                print(json.dumps(saida, ensure_ascii=False))
            elif comando in COMANDOS:
                controle.manual(comando)
            elif comando in ("t w", "t a", "t d"):
                controle.manual(comando[-1], transporte=True)
            elif comando in ("abrir", "fechar", "soltar"):
                controle.ponte.parar()
                controle.garra.posicionar("fechada" if comando == "fechar" else "aberta")
                print(f"Garra comandada para a posição {controle.garra.posicao}.")
            elif comando == "pegar":
                cm = controle.pegar()
                print(f"Fechamento comandado a {cm:.1f} cm. Confira se o bloco ficou preso.")
            elif comando:
                print("Comando desconhecido. Digite ajuda.")
        except (Bloqueado, ValueError) as exc:
            print(f"Comando interrompido. {exc}")


def executar(args, cfg):
    comando = args.comando
    if comando == "checar":
        itens = pendencias(cfg)
        if itens:
            print("Configuração válida, com dados pendentes.")
            for item in itens:
                print(f"- {item}")
        else:
            print("Configuração completa para os comandos de operação e coleta.")
        return 0
    if comando in ("teste-motor", "operar") and cfg["ponte_h"]["habilitacao"] is None:
        raise ValueError('Defina ponte_h.habilitacao como "jumpers" ou "gpio".')
    if comando == "operar":
        faltam = [lado for lado in DIRECOES if cfg["ultrassons"][lado]["trig"] is None]
        if faltam:
            raise ValueError("Preencha TRIG e ECHO de: " + ", ".join(faltam) + ".")
    if comando == "teste-motor":
        numero(args.potencia, "potencia", 0.10, 0.50)
        numero(args.duracao, "duracao", 0.05, 0.30)
    elif comando == "teste-servo":
        inteiro(args.pulso_us, "pulso em µs", 500, 2500)
    elif comando == "sensores":
        inteiro(args.amostras, "amostras", 0, 1_000_000)

    with ExitStack() as recursos:
        gpio, chip = abrir_gpio(recursos, cfg["gpiochip"])
        if comando in ("operar", "teste-motor"):
            ponte = PonteH(gpio, chip, cfg["ponte_h"])
            recursos.callback(ponte.parar)
        if comando in ("operar", "teste-servo"):
            garra = Garra(gpio, chip, cfg["garra"])
            recursos.callback(garra.desligar)
        if comando in ("operar", "sensores"):
            encoder = Encoder(gpio, chip, recursos, cfg["encoder"])
            ultrassons = Ultrassons(gpio, chip, recursos, cfg["ultrassons"])

        if comando == "operar":
            operar(Controle(ponte, garra, ultrassons, cfg), encoder)
        elif comando == "teste-motor":
            p = -args.potencia if args.re else args.potencia
            esq, dir_ = (p, 0) if args.lado == "esquerdo" else (0, p)
            ponte.pulso(esq, dir_, args.duracao)
            time.sleep(args.duracao)
        elif comando == "teste-servo":
            garra.testar_servo(args.lado, args.pulso_us)
        elif comando == "sensores":
            imu = None if args.sem_imu else Mpu6050(gpio, recursos, cfg["imu"])
            mostrar_sensores(ultrassons, encoder, imu, args.amostras)
        elif comando == "calibrar-imu":
            imu = Mpu6050(gpio, recursos, cfg["imu"])
            return executar_cli_calibracao(imu, args.config, args.rapido)
    return 0


def interromper(_sinal, _pilha):
    raise KeyboardInterrupt


def main(argv=None):
    args = argumentos(argv)
    signal.signal(signal.SIGTERM, interromper)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, interromper)
    try:
        try:
            cfg = carregar(args.config)
        except (KeyError, TypeError) as exc:
            raise ValueError(f"Campo ausente ou inválido no JSON. {exc}") from exc
        return executar(args, cfg)
    except KeyboardInterrupt:
        print("\nExecução encerrada.", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
