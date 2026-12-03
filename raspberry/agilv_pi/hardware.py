"""Drivers do Raspberry Pi. O lgpio só é carregado ao abrir o hardware."""

import struct
import time
from collections import deque
from dataclasses import dataclass
from threading import Event, Lock, Thread

from .configuracao import DIRECOES
from .pulsos import GpioSeguro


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
    if isinstance(getattr(lgpio, "__file__", None), str):
        gpio_seguro = GpioSeguro(lgpio)
        recursos.callback(gpio_seguro.encerrar)
        return gpio_seguro, handle
    return lgpio, handle


def parar_pwm(gpio, chip, pino):
    if gpio.tx_busy(chip, pino, gpio.TX_PWM):
        gpio.tx_pulse(chip, pino, 0, 0)


PWM_HZ = 500


def _duty_pwm_seguro(potencia):
    """Mantem duty cycle entre 6% e 94% (120-1880 us a 500 Hz) para evitar bad PWM micros no lgpio."""
    bruto = abs(potencia) * 100
    if bruto < 6.0:
        return 6.0
    if bruto > 94.0:
        return 94.0
    return bruto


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
        self._continuo = False
        self._estado_canais = [("off", 0.0), ("off", 0.0)]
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

    def _acionar(self, esquerda, direita, ciclos):
        potencias = [0.0, 0.0]
        potencias[self.esquerdo] = esquerda * self.polaridade[0]
        potencias[1 - self.esquerdo] = direita * self.polaridade[1]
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
                if ciclos == 0 and abs(potencia) >= 0.985:
                    self.gpio.gpio_write(self.chip, ativo, 1)
                else:
                    self.gpio.tx_pwm(self.chip, ativo, PWM_HZ, _duty_pwm_seguro(potencia), 0, ciclos)
        except BaseException:
            self.parar()
            raise

    def pulso(self, esquerda, direita, duracao):
        ciclos = max(1, int(duracao * PWM_HZ))
        self._acionar(esquerda, direita, ciclos)
        self._continuo = False
        self._estado_canais = [("off", 0.0), ("off", 0.0)]

    def parar_canal(self, indice):
        a, b, enable = self.canais[indice]
        pinos_pwm = (a, b) if enable is None else (enable,)
        ordem = (a, b) if enable is None else (enable, a, b)
        falha = None
        for pino in pinos_pwm:
            try:
                parar_pwm(self.gpio, self.chip, pino)
            except Exception as exc:
                falha = exc
        for pino in ordem:
            try:
                self.gpio.gpio_write(self.chip, pino, 0)
            except Exception as exc:
                falha = exc
        self._estado_canais[indice] = ("off", 0.0)
        if falha is not None:
            raise falha

    def dirigir(self, esquerda, direita):
        if esquerda == 0 and direita == 0:
            self.parar()
            return
        if (
            self._continuo
            and abs(esquerda - self.ultimas["esquerda"]) < 0.015
            and abs(direita - self.ultimas["direita"]) < 0.015
        ):
            return
        if not self._continuo:
            self.parar()
        potencias = [0.0, 0.0]
        potencias[self.esquerdo] = esquerda * self.polaridade[0]
        potencias[1 - self.esquerdo] = direita * self.polaridade[1]
        try:
            for i, ((a, b, enable), potencia) in enumerate(zip(self.canais, potencias)):
                if potencia == 0:
                    if self._estado_canais[i][0] != "off":
                        self.parar_canal(i)
                    continue
                modo = "dc" if abs(potencia) >= 0.985 else "pwm"
                novo = (modo, float(potencia))
                ant_modo, ant_pot = self._estado_canais[i]
                if ant_modo == modo and abs(ant_pot - potencia) < 0.001:
                    continue
                mesmo_sentido = ant_pot != 0 and (ant_pot > 0) == (potencia > 0)
                ativo = a if potencia > 0 else b
                if ant_modo != modo or not mesmo_sentido:
                    if ant_modo != "off":
                        self.parar_canal(i)
                    if enable is not None:
                        self.gpio.gpio_write(self.chip, ativo, 1)
                        ativo = enable
                elif enable is not None:
                    ativo = enable
                if modo == "dc":
                    self.gpio.gpio_write(self.chip, ativo, 1)
                else:
                    tx_room = getattr(self.gpio, "tx_room", None)
                    if callable(tx_room) and ant_modo == "pwm" and mesmo_sentido:
                        livre = tx_room(self.chip, ativo, self.gpio.TX_PWM)
                        if isinstance(livre, int) and livre <= 2:
                            self.parar_canal(i)
                            if enable is not None:
                                self.gpio.gpio_write(self.chip, a if potencia > 0 else b, 1)
                    self.gpio.tx_pwm(self.chip, ativo, PWM_HZ, _duty_pwm_seguro(potencia), 0, 0)
                self._estado_canais[i] = novo
            self.ultimas = {"esquerda": float(esquerda), "direita": float(direita)}
            self._continuo = True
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
        self._continuo = False
        self._estado_canais = [("off", 0.0), ("off", 0.0)]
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
            self.gpio.gpio_write(self.chip, self.trig, 1)
            try:
                fim_pulso = time.perf_counter_ns() + 15_000
                while time.perf_counter_ns() < fim_pulso:
                    pass
            finally:
                self.gpio.gpio_write(self.chip, self.trig, 0)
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


SILENCIO_POS_ECO_S = 0.038
CICLO_MIN_US_S = 0.065
JANELA_US = {"frente": 3, "esquerda": 5, "direita": 5}
VALIDADE_HISTORICO_US_S = 1.2
ENCODER_DEBOUNCE_US = 250


class Ultrassons:
    """Dispara um sensor por vez e intercala a frente entre os laterais."""

    def __init__(self, gpio, chip, recursos, cfg):
        self.sensores = {
            lado: Ultrassom(gpio, chip, recursos, cfg[lado]["trig"], cfg[lado]["echo"])
            for lado in DIRECOES if cfg[lado]["trig"] is not None
        }
        ordem = ("frente", "esquerda", "frente", "direita")
        self.ordem = [lado for lado in ordem if lado in self.sensores]
        self._historico = {
            lado: deque(maxlen=JANELA_US.get(lado, 5)) for lado in self.sensores
        }
        self.leituras = {}
        self.leituras_brutas = {}
        self.falha = None
        self.lock = Lock()
        self.fim = Event()
        self.worker = Thread(target=self._ler, name="ultrassons", daemon=True)
        if self.ordem:
            self.worker.start()
            recursos.callback(self.encerrar)

    def _filtrar(self, lado, leitura):
        hist = self._historico.setdefault(lado, deque(maxlen=JANELA_US.get(lado, 5)))
        if leitura.estado == "muito perto":
            hist.append(leitura)
            return leitura

        while hist and (leitura.instante - hist[0].instante) > VALIDADE_HISTORICO_US_S:
            hist.popleft()
        hist.append(leitura)

        oks = sorted(
            item.cm for item in hist if item.estado == "ok" and item.cm is not None
        )
        if not oks:
            return leitura

        meio = len(oks) // 2
        mediana = oks[meio] if len(oks) % 2 == 1 else (oks[meio - 1] + oks[meio]) / 2.0

        if leitura.estado == "ok":
            return Leitura(leitura.instante, "ok", mediana)
        if leitura.estado in ("fora de alcance", "sem pulso de echo", "echo sem descida") and len(oks) >= max(2, (len(hist) + 1) // 2):
            return Leitura(leitura.instante, "ok", mediana)
        return leitura

    def _ler(self):
        try:
            while not self.fim.is_set():
                for lado in self.ordem:
                    leitura = self.sensores[lado].medir()
                    filtrada = self._filtrar(lado, leitura)
                    with self.lock:
                        self.leituras[lado] = filtrada
                        self.leituras_brutas[lado] = leitura
                    decorrido = time.monotonic() - leitura.instante
                    if self.fim.wait(max(SILENCIO_POS_ECO_S, CICLO_MIN_US_S - decorrido)):
                        return
        except Exception as exc:
            with self.lock:
                self.falha = exc

    def atual(self, *, bruto=False):
        with self.lock:
            if self.falha is not None:
                raise RuntimeError(f"Falha no leitor de ultrassom. {self.falha}") from self.falha
            return (self.leituras_brutas if bruto else self.leituras).copy()

    def encerrar(self):
        self.fim.set()
        self.worker.join()


class Encoder:
    def __init__(self, gpio, chip, recursos, cfg):
        pino = cfg["gpio"]
        self.pulsos_por_volta = cfg["pulsos_por_volta"] if pino is not None else None
        self.alerta = None
        if pino is None:
            return
        gpio.gpio_claim_alert(chip, pino, gpio.RISING_EDGE, gpio.SET_PULL_UP)
        set_debounce = getattr(gpio, "gpio_set_debounce_micros", None)
        if callable(set_debounce):
            set_debounce(chip, pino, ENCODER_DEBOUNCE_US)
        self.alerta = gpio.callback(chip, pino, gpio.RISING_EDGE)
        recursos.callback(self.alerta.cancel)

    def contar(self):
        return self.alerta.tally() if self.alerta is not None else 0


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
