"""Drivers do Raspberry Pi. O lgpio só é carregado ao abrir o hardware."""

import struct
import time
from dataclasses import dataclass
from threading import Event, Lock, Thread

from .configuracao import DIRECOES


def distancias(ultrassons):
    leituras = ultrassons.atual()
    agora = time.monotonic()
    saida = {}
    for lado in DIRECOES:
        leitura = leituras.get(lado)
        if leitura is None:
            estado = "aguardando" if lado in ultrassons.sensores else "sem configuração"
            saida[lado] = {"estado": estado, "cm": None, "idade_s": None}
        else:
            saida[lado] = {
                "estado": leitura.estado,
                "cm": round(leitura.cm, 2) if leitura.cm is not None else None,
                "idade_s": round(agora - leitura.instante, 3),
            }
    return saida


def abrir_gpio(recursos, chip):
    try:
        import lgpio
    except ImportError as exc:
        raise RuntimeError("Instale python3-lgpio no Raspberry Pi.") from exc
    handle = lgpio.gpiochip_open(chip)
    recursos.callback(lgpio.gpiochip_close, handle)
    return lgpio, handle


def parar_pwm(gpio, chip, pino):
    if gpio.tx_busy(chip, pino, gpio.TX_PWM):
        gpio.tx_pulse(chip, pino, 0, 0)


PWM_HZ = 500


class PonteH:
    def __init__(self, gpio, chip, cfg):
        self.gpio, self.chip = gpio, chip
        self.canais = (
            (cfg["in1"], cfg["in2"], cfg["ena"]),
            (cfg["in3"], cfg["in4"], cfg["enb"]),
        )
        self.esquerdo = 0 if cfg["canal_esquerdo"] == "A" else 1
        self.polaridade = tuple(
            -1 if cfg[f"inverter_{lado}"] else 1 for lado in ("esquerdo", "direito")
        )
        self.ultimas = {"esquerda": 0.0, "direita": 0.0}
        self.pinos_pwm = []
        for _, _, enable in self.canais:
            if enable is not None:
                gpio.gpio_claim_output(chip, enable, 0)
                self.pinos_pwm.append(enable)
        for pino_a, pino_b, enable in self.canais:
            gpio.gpio_claim_output(chip, pino_a, 0)
            gpio.gpio_claim_output(chip, pino_b, 0)
            if enable is None:
                self.pinos_pwm.extend((pino_a, pino_b))

    def pulso(self, esquerda, direita, duracao):
        potencias = [0.0, 0.0]
        potencias[self.esquerdo] = esquerda * self.polaridade[0]
        potencias[1 - self.esquerdo] = direita * self.polaridade[1]
        ciclos = max(1, int(duracao * PWM_HZ))
        self.parar()
        self.ultimas = {"esquerda": float(esquerda), "direita": float(direita)}
        try:
            for (a, b, enable), potencia in zip(self.canais, potencias):
                if potencia == 0:
                    continue
                ativo = a if potencia > 0 else b
                if enable is not None:
                    self.gpio.gpio_write(self.chip, ativo, 1)
                    ativo = enable
                self.gpio.tx_pwm(self.chip, ativo, PWM_HZ, abs(potencia) * 100, 0, ciclos)
        except BaseException:
            self.parar()
            raise

    def parar(self):
        falha = None
        for pino in self.pinos_pwm:
            try:
                parar_pwm(self.gpio, self.chip, pino)
            except Exception as exc:
                falha = exc
        for a, b, enable in self.canais:
            ordem = (a, b) if enable is None else (enable, a, b)
            for pino in ordem:
                try:
                    self.gpio.gpio_write(self.chip, pino, 0)
                except Exception as exc:
                    falha = exc
        if falha is not None:
            raise falha
        self.ultimas = {"esquerda": 0.0, "direita": 0.0}


class Garra:
    def __init__(self, gpio, chip, cfg):
        self.gpio, self.chip = gpio, chip
        self.pinos = (cfg["servo_esquerdo"], cfg["servo_direito"])
        self.cfg = cfg
        self.posicao = "indefinida"
        for pino in self.pinos:
            gpio.gpio_claim_output(chip, pino, 0)

    def posicionar(self, posicao):
        pulsos = self.cfg[f"{posicao}_us"]
        if pulsos is None:
            raise ValueError(f"Calibre garra.{posicao}_us.")
        self.posicao = "indefinida"
        manter = posicao == "fechada" and self.cfg["manter_fechada"]
        self._acionar(zip(self.pinos, pulsos), manter)
        self.posicao = posicao

    def testar_servo(self, lado, pulso_us):
        pino = self.pinos[0 if lado == "esquerdo" else 1]
        self._acionar([(pino, pulso_us)], False)

    def _acionar(self, comandos, manter):
        self.desligar()
        espera = self.cfg["assentar_s"]
        ciclos = 0 if manter else round(espera * 50)
        concluido = False
        try:
            for pino, pulso in comandos:
                self.gpio.tx_servo(self.chip, pino, pulso, 50, 0, ciclos)
            time.sleep(espera + 0.02)
            concluido = True
        finally:
            if not manter or not concluido:
                self.desligar()

    def desligar(self):
        falha = None
        for pino in self.pinos:
            try:
                parar_pwm(self.gpio, self.chip, pino)
                self.gpio.gpio_write(self.chip, pino, 0)
            except Exception as exc:
                falha = exc
        if falha is not None:
            raise falha


@dataclass(frozen=True)
class Leitura:
    instante: float
    estado: str
    cm: float | None = None


class Ultrassom:
    def __init__(self, gpio, chip, recursos, trig, echo):
        self.gpio, self.chip, self.trig, self.echo = gpio, chip, trig, echo
        self.pronto = Event()
        self.lock = Lock()
        self.armado = False
        self.subida = None
        self.largura_ns = None
        gpio.gpio_claim_output(chip, trig, 0)
        gpio.gpio_claim_alert(chip, echo, gpio.BOTH_EDGES, gpio.SET_PULL_DOWN)
        alerta = gpio.callback(chip, echo, gpio.BOTH_EDGES, self._borda)
        recursos.callback(alerta.cancel)

    def _borda(self, _chip, _pino, nivel, instante_ns):
        with self.lock:
            if not self.armado:
                return
            if nivel == 1:
                self.subida = instante_ns
            elif nivel == 0 and self.subida is not None:
                self.largura_ns = instante_ns - self.subida
                self.armado = False
                self.pronto.set()

    def medir(self):
        instante = time.monotonic()
        if self.gpio.gpio_read(self.chip, self.echo):
            return Leitura(instante, "echo alto antes do disparo")
        with self.lock:
            self.pronto.clear()
            self.subida = None
            self.largura_ns = None
            self.armado = True
        try:
            self.gpio.tx_pulse(self.chip, self.trig, 15, 10, 0, 1)
            self.pronto.wait(0.052)
        finally:
            with self.lock:
                self.armado = False
                duracao = self.largura_ns
                houve_subida = self.subida is not None
        if duracao is None:
            estado = "echo sem descida" if houve_subida else "sem pulso de echo"
            return Leitura(instante, estado)
        if duracao <= 0:
            return Leitura(instante, "pulso inválido")
        cm = duracao * 0.00001715
        if cm < 2:
            return Leitura(instante, "muito perto", cm)
        if cm > 400:
            return Leitura(instante, "fora de alcance")
        return Leitura(instante, "ok", cm)


class Ultrassons:
    """Dispara um sensor por vez e intercala a frente entre os laterais."""

    def __init__(self, gpio, chip, recursos, cfg):
        self.sensores = {
            lado: Ultrassom(gpio, chip, recursos, cfg[lado]["trig"], cfg[lado]["echo"])
            for lado in DIRECOES if cfg[lado]["trig"] is not None
        }
        ordem = ("frente", "esquerda", "frente", "direita")
        self.ordem = [lado for lado in ordem if lado in self.sensores]
        self.leituras = {}
        self.falha = None
        self.lock = Lock()
        self.fim = Event()
        self.worker = Thread(target=self._ler, name="ultrassons", daemon=True)
        if self.ordem:
            self.worker.start()
            recursos.callback(self.encerrar)

    def _ler(self):
        try:
            while not self.fim.is_set():
                for lado in self.ordem:
                    leitura = self.sensores[lado].medir()
                    with self.lock:
                        self.leituras[lado] = leitura
                    if self.fim.wait(max(0, 0.065 - (time.monotonic() - leitura.instante))):
                        return
        except Exception as exc:
            with self.lock:
                self.falha = exc

    def atual(self):
        with self.lock:
            if self.falha is not None:
                raise RuntimeError(f"Falha no leitor de ultrassom. {self.falha}") from self.falha
            return self.leituras.copy()

    def encerrar(self):
        self.fim.set()
        self.worker.join()


class Encoder:
    def __init__(self, gpio, chip, recursos, cfg):
        pino = cfg["gpio"]
        self.pulsos_por_volta = cfg["pulsos_por_volta"]
        gpio.gpio_claim_alert(chip, pino, gpio.RISING_EDGE)
        self.alerta = gpio.callback(chip, pino, gpio.RISING_EDGE)
        recursos.callback(self.alerta.cancel)

    def contar(self):
        return self.alerta.tally()


class Mpu6050:
    def __init__(self, gpio, recursos, cfg):
        self.gpio = gpio
        self.handle = gpio.i2c_open(cfg["barramento"], cfg["endereco"])
        recursos.callback(gpio.i2c_close, self.handle)
        if gpio.i2c_read_byte_data(self.handle, 0x75) != 0x68:
            raise RuntimeError("O dispositivo I²C não se identificou como MPU-6050.")
        gpio.i2c_write_byte_data(self.handle, 0x6B, 0x01)
        gpio.i2c_write_byte_data(self.handle, 0x1A, 0x03)
        gpio.i2c_write_byte_data(self.handle, 0x1B, 0x00)
        gpio.i2c_write_byte_data(self.handle, 0x1C, 0x00)
        time.sleep(0.1)

    def ler(self):
        quantidade, dados = self.gpio.i2c_read_i2c_block_data(self.handle, 0x3B, 14)
        if quantidade != 14:
            raise RuntimeError("Leitura incompleta do MPU-6050.")
        ax, ay, az, temperatura, gx, gy, gz = struct.unpack(">hhhhhhh", dados)
        return {
            "acel_g": [v / 16384 for v in (ax, ay, az)],
            "giro_graus_s": [v / 131 for v in (gx, gy, gz)],
            "temperatura_c": temperatura / 340 + 36.53,
        }
