"""Carrega e valida a configuração antes de abrir os GPIOs."""

import json
from pathlib import Path

from .navegacao.tabuleiro import Tabuleiro


RAIZ = Path(__file__).resolve().parents[1]
PADRAO = RAIZ / "config" / "agv.json"
DIRECOES = ("frente", "esquerda", "direita")
DIMENSOES_TABULEIRO = ("raio_chassi_cm", "alcance_garra_cm", "raio_bloco_cm")


def numero(valor, nome, minimo, maximo):
    if type(valor) not in (int, float) or not minimo <= valor <= maximo:
        raise ValueError(f"{nome} deve estar entre {minimo} e {maximo}.")
    return valor


def inteiro(valor, nome, minimo, maximo):
    if type(valor) is not int:
        raise ValueError(f"{nome} deve ser um inteiro.")
    return numero(valor, nome, minimo, maximo)


def pulsos(valor, nome):
    if not isinstance(valor, list) or len(valor) != 2:
        raise ValueError(f"{nome} precisa de dois pulsos [esquerdo, direito] em µs.")
    return [inteiro(us, nome, 500, 2500) for us in valor]


def carregar(caminho):
    with Path(caminho).open(encoding="utf-8-sig") as arquivo:
        cfg = json.load(arquivo)
    validar(cfg)
    return cfg


def validar(cfg):
    inteiro(cfg["gpiochip"], "gpiochip", 0, 255)
    ponte = cfg["ponte_h"]
    modo = ponte["habilitacao"]
    if modo not in (None, "jumpers", "gpio"):
        raise ValueError('ponte_h.habilitacao deve ser "jumpers", "gpio" ou null.')
    enables = [ponte["ena"], ponte["enb"]]
    if modo in (None, "jumpers") and enables != [None, None]:
        raise ValueError('ENA e ENB ficam vazios sem habilitacao "gpio".')
    if modo == "gpio" and None in enables:
        raise ValueError('Preencha os GPIOs de ENA e ENB no modo "gpio".')
    if ponte["canal_esquerdo"] not in ("A", "B"):
        raise ValueError('ponte_h.canal_esquerdo deve ser "A" ou "B".')
    for campo in ("inverter_esquerdo", "inverter_direito"):
        if type(ponte[campo]) is not bool:
            raise ValueError(f"ponte_h.{campo} deve ser true ou false.")

    # BCM2/3 são usados pelo barramento I²C1 do MPU-6050.
    usados = {2: "SDA", 3: "SCL"}

    def registrar(nome, pino):
        inteiro(pino, nome, 0, 27)
        if pino in usados:
            raise ValueError(f"GPIO{pino} em uso por {usados[pino]} e {nome}.")
        usados[pino] = nome

    for campo in ("in1", "in2", "in3", "in4"):
        registrar(f"ponte_h.{campo}", ponte[campo])
    if modo == "gpio":
        for campo in ("ena", "enb"):
            registrar(f"ponte_h.{campo}", ponte[campo])

    garra = cfg["garra"]
    registrar("garra.servo_esquerdo", garra["servo_esquerdo"])
    registrar("garra.servo_direito", garra["servo_direito"])
    for campo in ("aberta_us", "fechada_us"):
        if garra[campo] is not None:
            pulsos(garra[campo], f"garra.{campo}")
    aberta, fechada = garra["aberta_us"], garra["fechada_us"]
    if aberta is not None and fechada is not None:
        if any(a == f for a, f in zip(aberta, fechada)):
            raise ValueError("Cada servo precisa de pulsos distintos para abrir e fechar.")
    numero(garra["assentar_s"], "garra.assentar_s", 0.2, 3)
    if type(garra["manter_fechada"]) is not bool:
        raise ValueError("garra.manter_fechada deve ser true ou false.")

    for lado in DIRECOES:
        sensor = cfg["ultrassons"][lado]
        trig, echo = sensor["trig"], sensor["echo"]
        if trig is None and echo is None:
            continue
        registrar(f"ultrassons.{lado}.trig", trig)
        registrar(f"ultrassons.{lado}.echo", echo)

    encoder = cfg["encoder"]
    if encoder["gpio"] is not None:
        registrar("encoder.gpio", encoder["gpio"])
    if encoder["pulsos_por_volta"] is not None:
        inteiro(encoder["pulsos_por_volta"], "encoder.pulsos_por_volta", 1, 100_000)
    imu = cfg["imu"]
    inteiro(imu["barramento"], "imu.barramento", 1, 255)
    if type(imu["endereco"]) is not int or imu["endereco"] not in (0x68, 0x69):
        raise ValueError("imu.endereco deve ser 104 (0x68) ou 105 (0x69).")
    inteiro(imu.get("eixo_giro", 2), "imu.eixo_giro", 0, 2)
    for campo, limite in (("bias_giro", 50), ("bias_acel", 2)):
        vetor = imu.get(campo)
        if vetor is not None:
            if not isinstance(vetor, list) or len(vetor) != 3:
                raise ValueError(f"imu.{campo} precisa de 3 valores [x, y, z].")
            for v in vetor:
                numero(v, f"imu.{campo}", -limite, limite)
    if type(imu.get("estabilizar_reto", True)) is not bool:
        raise ValueError("imu.estabilizar_reto deve ser true ou false.")

    mov, coleta = cfg["movimento"], cfg["coleta"]
    numero(mov["potencia"], "movimento.potencia", 0.10, 1.0)
    numero(mov["passo_s"], "movimento.passo_s", 0.05, 0.5)
    numero(mov["folga_frente_cm"], "movimento.folga_frente_cm", 5, 350)
    numero(mov["folga_lateral_cm"], "movimento.folga_lateral_cm", 5, 350)
    numero(coleta["potencia"], "coleta.potencia", 0.10, mov["potencia"])
    numero(coleta["passo_s"], "coleta.passo_s", 0.05, min(0.25, mov["passo_s"]))
    numero(coleta["limite_s"], "coleta.limite_s", 2, 20)
    inicio = numero(coleta["inicio_max_cm"], "coleta.inicio_max_cm", 4, 80)
    minimo, maximo = coleta["encaixe_min_cm"], coleta["encaixe_max_cm"]
    if minimo is not None:
        numero(minimo, "coleta.encaixe_min_cm", 2, inicio)
    if maximo is not None:
        numero(maximo, "coleta.encaixe_max_cm", 2, inicio)
    if minimo is not None and maximo is not None and not minimo < maximo < inicio:
        raise ValueError("É necessário encaixe_min_cm < encaixe_max_cm < inicio_max_cm.")

    tabuleiro = cfg.get("tabuleiro", {})
    divisoes = inteiro(tabuleiro.get("divisoes", 8), "tabuleiro.divisoes", 2, 8)
    bloqueadas = tabuleiro.get("bloqueadas", [])
    if not isinstance(bloqueadas, list):
        raise ValueError("tabuleiro.bloqueadas deve ser uma lista de casas.")
    Tabuleiro(divisoes, bloqueadas)
    sinal = tabuleiro.get("sinal_giro", 1)
    if type(sinal) is not int or sinal not in (-1, 1):
        raise ValueError("tabuleiro.sinal_giro deve ser 1 ou -1.")
    sensores_cm = tabuleiro.get("localizacao_paredes")
    if sensores_cm is not None:
        if not isinstance(sensores_cm, dict) or set(sensores_cm) != set(DIRECOES):
            raise ValueError("tabuleiro.localizacao_paredes deve informar frente, esquerda e direita.")
        for lado in DIRECOES:
            campo = f"tabuleiro.localizacao_paredes.{lado}"
            offset = sensores_cm[lado]
            if not isinstance(offset, list) or len(offset) != 2:
                raise ValueError(f"{campo} precisa de duas coordenadas em cm.")
            for coordenada in offset:
                numero(coordenada, campo, -60, 60)
    for campo, minimo, maximo in (("cm_por_pulso", 0.0001, 25), ("raio_chassi_cm", 1, 60),
                                   ("alcance_garra_cm", 1, 60), ("raio_bloco_cm", 0.5, 25)):
        valor = tabuleiro.get(campo)
        if valor is not None:
            numero(valor, f"tabuleiro.{campo}", minimo, maximo)


def pendencias(cfg):
    itens = []
    if cfg["ponte_h"]["habilitacao"] is None:
        itens.append("confirme a habilitação de ENA/ENB em ponte_h")
    for lado in DIRECOES:
        if cfg["ultrassons"][lado]["trig"] is None:
            itens.append(f"preencha TRIG e ECHO de ultrassons.{lado}")
    garra = cfg["garra"]
    if garra["aberta_us"] is None or garra["fechada_us"] is None:
        itens.append("calibre garra.aberta_us e garra.fechada_us")
    coleta = cfg["coleta"]
    if coleta["encaixe_min_cm"] is None or coleta["encaixe_max_cm"] is None:
        itens.append("calibre a faixa de encaixe do ultrassom em coleta")
    return itens
