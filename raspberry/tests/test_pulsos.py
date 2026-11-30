import sys
import time
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from agilv_pi.configuracao import PADRAO, carregar
from agilv_pi.hardware import Garra, PonteH, abrir_gpio
from agilv_pi.pulsos import GeradorPulsosC, GpioSeguro, compilar_ou_carregar_c


def _mock_gpio_sem_lg_tx():
    def proibido(*_args, **_kwargs):
        raise AssertionError("proibido chamar lgpio.tx_*")

    gpio = Mock()
    gpio.TX_PWM = 0
    gpio.TX_WAVE = 1
    gpio.tx_pwm.side_effect = proibido
    gpio.tx_servo.side_effect = proibido
    gpio.tx_pulse.side_effect = proibido
    gpio.tx_busy.side_effect = proibido
    gpio.tx_room.side_effect = proibido
    return gpio


class PulsosSeguroTest(unittest.TestCase):
    def test_ponte_e_garra_operam_apenas_via_gpio_write(self):
        raw = _mock_gpio_sem_lg_tx()
        cfg = carregar(PADRAO)
        cfg["ponte_h"].update(habilitacao="jumpers", canal_esquerdo="A", inverter_esquerdo=False, inverter_direito=False)
        cfg["garra"].update(aberta_us=[1100, 1900], fechada_us=[1500, 1500], assentar_s=0.06)

        gpio = GpioSeguro(raw, forcar_python=True)
        try:
            self.assertEqual(gpio.backend, "python")
            ponte = PonteH(gpio, 0, cfg["ponte_h"])
            garra = Garra(gpio, 0, cfg["garra"])

            ponte.dirigir(0.85, 0.85)
            time.sleep(0.03)
            self.assertEqual(gpio.tx_busy(0, cfg["ponte_h"]["in1"]), 1)
            self.assertEqual(gpio.tx_busy(0, cfg["ponte_h"]["in3"]), 1)

            ponte.dirigir(0.90, -0.90)
            time.sleep(0.02)
            ponte.parar()
            self.assertEqual(gpio.tx_busy(0, cfg["ponte_h"]["in1"]), 0)
            self.assertEqual(gpio.tx_busy(0, cfg["ponte_h"]["in4"]), 0)

            garra.posicionar("fechada")
            garra.posicionar("aberta")
            self.assertEqual(garra.posicao, "aberta")
            self.assertGreater(raw.gpio_write.call_count, 4)
        finally:
            gpio.encerrar()
            raw.tx_pwm.assert_not_called()
            raw.tx_servo.assert_not_called()
            raw.tx_pulse.assert_not_called()

    def test_ciclos_finitos_encerram_em_nivel_baixo(self):
        raw = _mock_gpio_sem_lg_tx()
        gpio = GpioSeguro(raw, forcar_python=True)
        try:
            gpio.tx_servo(0, 23, 1500, 50, 0, 3)
            self.assertEqual(gpio.tx_busy(0, 23), 1)
            prazo = time.monotonic() + 0.5
            while gpio.tx_busy(0, 23) and time.monotonic() < prazo:
                time.sleep(0.01)
            self.assertEqual(gpio.tx_busy(0, 23), 0)
            ultimo_23 = [c.args for c in raw.gpio_write.call_args_list if c.args[1] == 23][-1]
            self.assertEqual(ultimo_23, (0, 23, 0))
        finally:
            gpio.encerrar()

    def test_atualizacao_continua_e_parada_imediata_sem_esgotar_fila(self):
        raw = _mock_gpio_sem_lg_tx()
        gpio = GpioSeguro(raw, forcar_python=True)
        try:
            for i in range(200):
                duty = 10.0 + (i % 80)
                room = gpio.tx_pwm(0, 12, 500, duty, 0, 0)
                self.assertGreaterEqual(room, 3)
                self.assertEqual(gpio.tx_room(0, 12), 8)
                if i % 25 == 24:
                    gpio.tx_pulse(0, 12, 0, 0)
                    self.assertEqual(gpio.tx_busy(0, 12), 0)
            gpio.tx_pulse(0, 12, 0, 0)
            self.assertEqual(gpio.tx_busy(0, 12), 0)
        finally:
            gpio.encerrar()

    def test_validacao_parametros_e_delegacao(self):
        raw = _mock_gpio_sem_lg_tx()
        raw.i2c_open.return_value = 42
        gpio = GpioSeguro(raw, forcar_python=True)
        try:
            self.assertEqual(gpio.i2c_open(1, 0x68), 42)
            with self.assertRaises(RuntimeError):
                gpio.tx_pwm(0, 5, 20000, 50)
            with self.assertRaises(RuntimeError):
                gpio.tx_pwm(0, 5, 500, 120)
            with self.assertRaises(RuntimeError):
                gpio.tx_servo(0, 23, 300, 50)
        finally:
            gpio.encerrar()

    def test_abrir_gpio_envolve_modulo_real_em_gpio_seguro(self):
        raw = _mock_gpio_sem_lg_tx()
        raw.__file__ = "/usr/lib/python3/dist-packages/lgpio.py"
        raw.gpiochip_open.return_value = 7
        with (
            patch.dict(sys.modules, {"lgpio": raw}),
            patch("agilv_pi.pulsos.compilar_ou_carregar_c", return_value=None),
            ExitStack() as recursos,
        ):
            gpio, handle = abrir_gpio(recursos, 0)
            self.assertEqual(handle, 7)
            self.assertIsInstance(gpio, GpioSeguro)
            gpio.tx_pwm(handle, 5, 500, 85.0, 0, 0)
            self.assertEqual(gpio.tx_busy(handle, 5), 1)
        raw.gpiochip_close.assert_called_once_with(7)
        raw.tx_pwm.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Motor C é compilado apenas no Linux")
    def test_backend_c_cruza_virada_de_segundo_sem_travar(self):
        lib = compilar_ou_carregar_c()
        if lib is None:
            self.skipTest("gcc/liblgpio indisponíveis neste host Linux")
        backend = GeradorPulsosC(lib)
        try:
            def parar_pino_teste(pino):
                try:
                    backend.tx_pulse(9999, pino, 0, 0)
                except RuntimeError as exc:
                    # Handle 9999 é propositalmente inválido para não acionar o hardware real durante o teste.
                    self.assertIn("(-5)", str(exc))

            # Percorre > 1,05 s cruzando obrigatoriamente uma virada de segundo inteiro
            # do CLOCK_MONOTONIC enquanto alterna pulsos (gatilho original do liblgpio).
            t_fim = time.monotonic() + 1.05
            count = 0
            while time.monotonic() < t_fim:
                duty = 70.0 + (count % 20)
                room = backend.tx_pwm(9999, 12, 500, duty, 0, 0)
                self.assertEqual(room, 8)
                if count % 10 == 0:
                    backend.tx_servo(9999, 23, 1500, 50, 0, 2)
                if count % 15 == 14:
                    parar_pino_teste(12)
                    self.assertEqual(backend.tx_busy(9999, 12), 0)
                count += 1
                time.sleep(0.002)
            parar_pino_teste(12)
            parar_pino_teste(23)
            self.assertEqual(backend.tx_busy(9999, 12), 0)
            self.assertEqual(backend.tx_busy(9999, 23), 0)
        finally:
            backend.encerrar()


if __name__ == "__main__":
    unittest.main()
