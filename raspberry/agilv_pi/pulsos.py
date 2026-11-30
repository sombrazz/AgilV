"""Motor de pulsos monotônico livre do bug `clock_nanosleep(-EINVAL)` do liblgpio."""

import ctypes
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path


_DIRETORIO = Path(__file__).resolve().parent
_FONTE_C = _DIRETORIO / "_pulsos_rt.c"
_SLOT_SALA_COMPAT = 8


def _verificar_retorno(codigo):
    if codigo < 0:
        raise RuntimeError(f"Erro no gerador de pulsos ({codigo}).")
    return codigo


def _parametros_pwm(freq_hz, duty_pct):
    if freq_hz == 0:
        return 0, 0
    if freq_hz < 0.1 or freq_hz > 10000.0:
        raise RuntimeError(f"Frequência PWM inválida: {freq_hz}")
    if duty_pct < 0.0 or duty_pct > 100.0:
        raise RuntimeError(f"Duty cycle PWM inválido: {duty_pct}")
    if duty_pct == 0.0:
        return 0, 0
    periodo_us = 1_000_000.0 / float(freq_hz)
    periodo_int = round(periodo_us)
    on_us = min(periodo_int, round((float(duty_pct) / 100.0) * periodo_us))
    off_us = max(0, periodo_int - on_us)
    return on_us, off_us


def _parametros_servo(width_us, freq_hz):
    if width_us == 0:
        return 0, 0
    if freq_hz < 40 or freq_hz > 500:
        raise RuntimeError(f"Frequência de servo inválida: {freq_hz}")
    if width_us < 500 or width_us > 2500:
        raise RuntimeError(f"Pulso de servo inválido: {width_us}")
    periodo_us = round(1_000_000.0 / float(freq_hz))
    off_us = periodo_us - int(width_us)
    if off_us < 0:
        raise RuntimeError(f"Largura de pulso excede o período: {width_us} us")
    return int(width_us), off_us


def _caminho_so():
    arq = platform.machine() or "unknown"
    return _DIRETORIO / f"_pulsos_rt.{arq}.so"


def compilar_ou_carregar_c():
    """Carrega `_pulsos_rt.<arch>.so` ou compila com gcc quando disponível no Linux."""
    if not sys.platform.startswith("linux") or not _FONTE_C.exists():
        return None
    so_path = _caminho_so()
    precisa_compilar = (
        not so_path.exists()
        or _FONTE_C.stat().st_mtime > so_path.stat().st_mtime
    )
    if precisa_compilar:
        gcc = shutil.which("gcc")
        if not gcc:
            return None
        tmp_path = so_path.with_name(f"{so_path.name}.tmp.{os.getpid()}")
        try:
            proc = subprocess.run(
                [
                    gcc,
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-shared",
                    "-fPIC",
                    "-pthread",
                    str(_FONTE_C),
                    "-llgpio",
                    "-o",
                    str(tmp_path),
                ],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if proc.returncode != 0:
                return None
            os.replace(tmp_path, so_path)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            return None

    try:
        lib = ctypes.CDLL(str(so_path))
    except OSError:
        return None

    lib.agv_pulsos_iniciar.argtypes = []
    lib.agv_pulsos_iniciar.restype = ctypes.c_int

    lib.agv_pulsos_encerrar.argtypes = []
    lib.agv_pulsos_encerrar.restype = None

    lib.agv_tx_pulse.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.agv_tx_pulse.restype = ctypes.c_int

    lib.agv_tx_pwm.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_double,
        ctypes.c_double,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.agv_tx_pwm.restype = ctypes.c_int

    lib.agv_tx_servo.argtypes = [
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    lib.agv_tx_servo.restype = ctypes.c_int

    lib.agv_tx_busy.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.agv_tx_busy.restype = ctypes.c_int

    lib.agv_tx_room.argtypes = [ctypes.c_int, ctypes.c_int]
    lib.agv_tx_room.restype = ctypes.c_int

    if lib.agv_pulsos_iniciar() != 0:
        return None
    return lib


class GeradorPulsosC:
    """Backend em C (`_pulsos_rt`) usando `lgGpioWrite` e relógio monotônico inteiro."""

    def __init__(self, lib):
        self._lib = lib
        self._encerrado = False

    def tx_pulse(self, chip, pino, pulse_on, pulse_off, pulse_offset=0, pulse_cycles=0):
        return _verificar_retorno(
            self._lib.agv_tx_pulse(
                int(chip),
                int(pino),
                int(pulse_on),
                int(pulse_off),
                int(pulse_offset),
                int(pulse_cycles),
            )
        )

    def tx_pwm(
        self,
        chip,
        pino,
        pwm_frequency,
        pwm_duty_cycle,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        return _verificar_retorno(
            self._lib.agv_tx_pwm(
                int(chip),
                int(pino),
                float(pwm_frequency),
                float(pwm_duty_cycle),
                int(pulse_offset),
                int(pulse_cycles),
            )
        )

    def tx_servo(
        self,
        chip,
        pino,
        pulse_width,
        servo_frequency=50,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        return _verificar_retorno(
            self._lib.agv_tx_servo(
                int(chip),
                int(pino),
                int(pulse_width),
                int(servo_frequency),
                int(pulse_offset),
                int(pulse_cycles),
            )
        )

    def tx_busy(self, chip, pino):
        return _verificar_retorno(self._lib.agv_tx_busy(int(chip), int(pino)))

    def tx_room(self, chip, pino):
        return _verificar_retorno(self._lib.agv_tx_room(int(chip), int(pino)))

    def encerrar(self):
        if not self._encerrado:
            self._encerrado = True
            self._lib.agv_pulsos_encerrar()


@dataclass
class _EstadoPinoPy:
    handle: int
    gpio: int
    fase: int
    on_ns: int
    off_ns: int
    prox_ns: int
    ciclos_restantes: int
    pendente: tuple | None = None


_FASE_ESPERA_OFFSET = 0
_FASE_ALTO = 1
_FASE_BAIXO = 2


class GeradorPulsosPy:
    """Fallback em Python puro com a mesma máquina de estados monotônica em ns."""

    def __init__(self, raw_gpio):
        self._raw = raw_gpio
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._slots = {}
        self._parar = False
        self._encerrado = False
        self._worker = threading.Thread(
            target=self._loop, name="pulsos-py", daemon=True
        )
        self._worker.start()

    def _iniciar_ou_promover(self, chave, handle, pino, on_ns, off_ns, ciclos, agora):
        if on_ns == 0 and off_ns == 0:
            self._raw.gpio_write(handle, pino, 0)
            self._slots.pop(chave, None)
            return
        if on_ns > 0:
            self._raw.gpio_write(handle, pino, 1)
            fase = _FASE_ALTO
            prox_ns = agora + on_ns
        else:
            self._raw.gpio_write(handle, pino, 0)
            fase = _FASE_BAIXO
            prox_ns = agora + off_ns
        self._slots[chave] = _EstadoPinoPy(
            handle=handle,
            gpio=pino,
            fase=fase,
            on_ns=on_ns,
            off_ns=off_ns,
            prox_ns=prox_ns,
            ciclos_restantes=ciclos,
        )

    @staticmethod
    def _avancar_borda(prevista_ns, duracao_ns, agora):
        prox = prevista_ns + duracao_ns
        if prox <= agora:
            prox = agora + duracao_ns
        return prox

    def _processar_slot(self, chave, slot, agora):
        if slot.prox_ns > agora:
            return
        if slot.fase == _FASE_ESPERA_OFFSET:
            if slot.on_ns > 0:
                self._raw.gpio_write(slot.handle, slot.gpio, 1)
                slot.fase = _FASE_ALTO
                slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.on_ns, agora)
            else:
                self._raw.gpio_write(slot.handle, slot.gpio, 0)
                slot.fase = _FASE_BAIXO
                slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.off_ns, agora)
            return
        if slot.fase == _FASE_ALTO:
            if slot.ciclos_restantes > 0:
                slot.ciclos_restantes -= 1
            if slot.off_ns > 0:
                self._raw.gpio_write(slot.handle, slot.gpio, 0)
                slot.fase = _FASE_BAIXO
                slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.off_ns, agora)
                return
            if slot.pendente is not None:
                p_on, p_off, p_ciclos = slot.pendente
                self._iniciar_ou_promover(
                    chave, slot.handle, slot.gpio, p_on, p_off, p_ciclos, agora
                )
                return
            if slot.ciclos_restantes == 0:
                self._raw.gpio_write(slot.handle, slot.gpio, 0)
                self._slots.pop(chave, None)
                return
            slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.on_ns, agora)
            return

        if slot.pendente is not None:
            p_on, p_off, p_ciclos = slot.pendente
            self._iniciar_ou_promover(
                chave, slot.handle, slot.gpio, p_on, p_off, p_ciclos, agora
            )
            return
        if slot.ciclos_restantes == 0:
            self._raw.gpio_write(slot.handle, slot.gpio, 0)
            self._slots.pop(chave, None)
            return
        if slot.on_ns > 0:
            self._raw.gpio_write(slot.handle, slot.gpio, 1)
            slot.fase = _FASE_ALTO
            slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.on_ns, agora)
        else:
            slot.prox_ns = self._avancar_borda(slot.prox_ns, slot.off_ns, agora)

    def _loop(self):
        with self._cond:
            while not self._parar:
                agora = time.monotonic_ns()
                for chave, slot in list(self._slots.items()):
                    self._processar_slot(chave, slot, agora)
                if self._parar:
                    break
                if not self._slots:
                    self._cond.wait()
                    continue
                menor_prox = min(s.prox_ns for s in self._slots.values())
                atraso_ns = menor_prox - time.monotonic_ns()
                if atraso_ns > 0:
                    self._cond.wait(timeout=atraso_ns / 1_000_000_000.0)

    def tx_pulse(self, chip, pino, pulse_on, pulse_off, pulse_offset=0, pulse_cycles=0):
        if pulse_on < 0 or pulse_off < 0 or pulse_offset < 0 or pulse_cycles < 0:
            raise RuntimeError("Parâmetros negativos de pulso são inválidos.")
        handle = int(chip)
        gpio = int(pino)
        chave = (handle, gpio)
        with self._cond:
            if pulse_on == 0 and pulse_off == 0:
                self._slots.pop(chave, None)
                self._raw.gpio_write(handle, gpio, 0)
                self._cond.notify_all()
                return 0
            on_ns = int(pulse_on) * 1000
            off_ns = int(pulse_off) * 1000
            ciclos = int(pulse_cycles) if pulse_cycles > 0 else -1
            existente = self._slots.get(chave)
            if existente is not None:
                existente.pendente = (on_ns, off_ns, ciclos)
                self._cond.notify_all()
                return _SLOT_SALA_COMPAT
            agora = time.monotonic_ns()
            if pulse_offset > 0:
                self._raw.gpio_write(handle, gpio, 0)
                self._slots[chave] = _EstadoPinoPy(
                    handle=handle,
                    gpio=gpio,
                    fase=_FASE_ESPERA_OFFSET,
                    on_ns=on_ns,
                    off_ns=off_ns,
                    prox_ns=agora + int(pulse_offset) * 1000,
                    ciclos_restantes=ciclos,
                )
            else:
                self._iniciar_ou_promover(chave, handle, gpio, on_ns, off_ns, ciclos, agora)
            self._cond.notify_all()
            return _SLOT_SALA_COMPAT

    def tx_pwm(
        self,
        chip,
        pino,
        pwm_frequency,
        pwm_duty_cycle,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        on_us, off_us = _parametros_pwm(pwm_frequency, pwm_duty_cycle)
        if on_us == 0 and off_us == 0:
            return self.tx_pulse(chip, pino, 0, 0, 0, 0)
        return self.tx_pulse(chip, pino, on_us, off_us, pulse_offset, pulse_cycles)

    def tx_servo(
        self,
        chip,
        pino,
        pulse_width,
        servo_frequency=50,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        on_us, off_us = _parametros_servo(pulse_width, servo_frequency)
        if on_us == 0 and off_us == 0:
            return self.tx_pulse(chip, pino, 0, 0, 0, 0)
        return self.tx_pulse(chip, pino, on_us, off_us, pulse_offset, pulse_cycles)

    def tx_busy(self, chip, pino):
        chave = (int(chip), int(pino))
        with self._lock:
            return 1 if chave in self._slots else 0

    def tx_room(self, chip, pino):
        return _SLOT_SALA_COMPAT

    def encerrar(self):
        worker = None
        with self._cond:
            if self._encerrado:
                return
            self._encerrado = True
            self._parar = True
            for slot in list(self._slots.values()):
                try:
                    self._raw.gpio_write(slot.handle, slot.gpio, 0)
                except Exception:
                    pass
            self._slots.clear()
            self._cond.notify_all()
            worker = self._worker
        if worker is not None:
            worker.join(timeout=1.0)


class GpioSeguro:
    """Wrapper sobre `lgpio` que roteia 100% dos pulsos/PWM/servos fora de `lgPthTx`."""

    TX_PWM = 0
    TX_WAVE = 1

    def __init__(self, raw_gpio, *, forcar_python=False):
        self._raw = raw_gpio
        self.TX_PWM = getattr(raw_gpio, "TX_PWM", 0)
        self.TX_WAVE = getattr(raw_gpio, "TX_WAVE", 1)
        eh_modulo_real = isinstance(getattr(raw_gpio, "__file__", None), str)
        lib = None if (forcar_python or not eh_modulo_real) else compilar_ou_carregar_c()
        if lib is not None:
            self._gerador = GeradorPulsosC(lib)
            self.backend = "c"
        else:
            self._gerador = GeradorPulsosPy(raw_gpio)
            self.backend = "python"

    def tx_pwm(
        self,
        chip,
        pino,
        pwm_frequency,
        pwm_duty_cycle,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        return self._gerador.tx_pwm(
            chip, pino, pwm_frequency, pwm_duty_cycle, pulse_offset, pulse_cycles
        )

    def tx_servo(
        self,
        chip,
        pino,
        pulse_width,
        servo_frequency=50,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        return self._gerador.tx_servo(
            chip, pino, pulse_width, servo_frequency, pulse_offset, pulse_cycles
        )

    def tx_pulse(
        self,
        chip,
        pino,
        pulse_on,
        pulse_off,
        pulse_offset=0,
        pulse_cycles=0,
    ):
        return self._gerador.tx_pulse(
            chip, pino, pulse_on, pulse_off, pulse_offset, pulse_cycles
        )

    def tx_busy(self, chip, pino, kind=None):
        return self._gerador.tx_busy(chip, pino)

    def tx_room(self, chip, pino, kind=None):
        return self._gerador.tx_room(chip, pino)

    def encerrar(self):
        self._gerador.encerrar()

    def __getattr__(self, nome):
        return getattr(self._raw, nome)
