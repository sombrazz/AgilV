import struct
import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from unittest.mock import Mock, call, patch

from agilv_pi.cli import argumentos, executar
from agilv_pi.configuracao import PADRAO, carregar, pendencias, validar
from agilv_pi.controle import Bloqueado, Controle
from agilv_pi.hardware import Encoder, Garra, Leitura, Mpu6050, PonteH, Ultrassom, Ultrassons


class ConfiguracaoTest(unittest.TestCase):
    def test_pinagem_incompleta_fica_visivel(self):
        cfg = carregar(PADRAO)
        cfg["ultrassons"]["frente"] = {"trig": None, "echo": None}
        self.assertIn("preencha TRIG e ECHO de ultrassons.frente", pendencias(cfg))

    def test_gpio_do_i2c_nao_pode_ser_reutilizado(self):
        cfg = carregar(PADRAO)
        cfg["ultrassons"]["frente"] = {"trig": 2, "echo": 19}
        with self.assertRaisesRegex(ValueError, "GPIO2 em uso"):
            validar(cfg)


class HardwareTest(unittest.TestCase):
    def test_pwm_nos_inputs_quando_houver_jumpers(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="jumpers", canal_esquerdo="A", inverter_esquerdo=False, inverter_direito=False)
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        ponte.pulso(0.3, -0.25, 0.2)
        self.assertEqual(gpio.tx_pwm.call_args_list, [
            call(0, 5, 500, 30, 0, 100),
            call(0, cfg["in4"], 500, 25, 0, 100),
        ])

    def test_pulso_registra_ultima_potencia_por_lado(self):
        cfg = carregar(PADRAO)["ponte_h"]
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        ponte.pulso(0.3, -0.25, 0.2)
        self.assertEqual(ponte.ultimas, {"esquerda": 0.3, "direita": -0.25})
        ponte.parar()
        self.assertEqual(ponte.ultimas, {"esquerda": 0.0, "direita": 0.0})

    def test_dirigir_usa_pwm_continuo_sem_reiniciar_na_mesma_potencia(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="jumpers", canal_esquerdo="A", inverter_esquerdo=False, inverter_direito=False)
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        ponte.dirigir(0.35, 0.35)
        self.assertEqual(gpio.tx_pwm.call_args_list, [
            call(0, 5, 500, 35.0, 0, 0),
            call(0, 7, 500, 35.0, 0, 0),
        ])
        gpio.tx_pwm.reset_mock()
        ponte.dirigir(0.35, 0.35)
        gpio.tx_pwm.assert_not_called()
        ponte.dirigir(-0.35, 0.35)
        self.assertEqual(gpio.tx_pwm.call_args_list, [
            call(0, 6, 500, 35.0, 0, 0),
        ])
        ponte.parar()
        self.assertEqual(ponte.ultimas, {"esquerda": 0.0, "direita": 0.0})

    def test_dirigir_em_potencia_maxima_usa_nivel_alto_continuo(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="jumpers", canal_esquerdo="A", inverter_esquerdo=False, inverter_direito=False)
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        gpio.gpio_write.reset_mock()
        ponte.dirigir(1.0, -1.0)
        gpio.tx_pwm.assert_not_called()
        self.assertEqual(gpio.gpio_write.call_args_list[-2:], [
            call(0, 5, 1),
            call(0, cfg["in4"], 1),
        ])

    def test_pwm_limita_duty_entre_6_e_94_porcento_evitando_bad_pwm_micros(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="jumpers", canal_esquerdo="A", inverter_esquerdo=False, inverter_direito=False)
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        ponte.pulso(0.97, -0.02, 0.1)
        self.assertEqual(gpio.tx_pwm.call_args_list, [
            call(0, 5, 500, 94.0, 0, 50),
            call(0, cfg["in4"], 500, 6.0, 0, 50),
        ])
        gpio.tx_pwm.reset_mock()
        gpio.gpio_write.reset_mock()
        ponte.dirigir(0.97, 1.0)
        gpio.tx_pwm.assert_called_once_with(0, 5, 500, 94.0, 0, 0)
        self.assertEqual(gpio.gpio_write.call_args_list[-1], call(0, 7, 1))

    def test_pwm_nos_enables_e_direcao_conforme_calibracao(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="gpio", ena=17, enb=27, canal_esquerdo="B", inverter_esquerdo=True)
        gpio = Mock()
        ponte = PonteH(gpio, 0, cfg)
        ponte.pulso(0.3, 0, 0.1)
        gpio.gpio_write.assert_called_with(0, cfg["in4"], 1)
        gpio.tx_pwm.assert_called_once_with(0, 27, 500, 30, 0, 50)

    def test_retorno_de_erro_no_segundo_motor_para_os_dois(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="gpio", ena=17, enb=27)
        gpio = Mock()
        gpio.tx_pwm.side_effect = (0, RuntimeError("falha de PWM"))
        ponte = PonteH(gpio, 0, cfg)
        with self.assertRaisesRegex(RuntimeError, "falha de PWM"):
            ponte.pulso(0.3, 0.3, 0.2)
        self.assertEqual(ponte.ultimas, {"esquerda": 0.0, "direita": 0.0})
        self.assertEqual(gpio.tx_pulse.call_args_list[-2:], [call(0, 17, 0, 0), call(0, 27, 0, 0)])

    def test_parar_ignora_pinos_sem_pwm_ativo(self):
        cfg = carregar(PADRAO)["ponte_h"]
        cfg.update(habilitacao="gpio", ena=17, enb=27)
        gpio = Mock()
        gpio.tx_busy.return_value = 0
        ponte = PonteH(gpio, 0, cfg)
        ponte.parar()
        gpio.tx_pulse.assert_not_called()
        gpio.gpio_write.assert_any_call(0, 17, 0)
        gpio.gpio_write.assert_any_call(0, 27, 0)

    def test_servo_nao_tenta_parar_pwm_inexistente(self):
        cfg = carregar(PADRAO)["garra"]
        gpio = Mock()
        gpio.tx_busy.return_value = 0
        garra = Garra(gpio, 0, cfg)
        with patch("agilv_pi.hardware.time.sleep"):
            garra.testar_servo("esquerdo", 1500)
        gpio.tx_servo.assert_called_once_with(0, 23, 1500, 50, 0, 35)
        gpio.tx_pulse.assert_not_called()

    def test_servo_para_pwm_ativo_ao_desligar(self):
        cfg = carregar(PADRAO)["garra"]
        gpio = Mock()
        gpio.tx_busy.return_value = 1
        garra = Garra(gpio, 0, cfg)
        garra.desligar()
        self.assertEqual(gpio.tx_pulse.call_args_list, [call(0, 23, 0, 0), call(0, 24, 0, 0)])

    def test_ultrassom_usa_largura_entre_bordas(self):
        gpio = Mock(gpio_read=Mock(return_value=0))
        with ExitStack() as recursos:
            sensor = Ultrassom(gpio, 0, recursos, 17, 27)

            def gerar_eco(_chip, pino, nivel):
                if pino == 17 and nivel == 0:
                    sensor._borda(0, 27, 1, 2_000_000)
                    sensor._borda(0, 27, 0, 3_000_000)

            gpio.gpio_write.side_effect = gerar_eco
            leitura = sensor.medir()
            self.assertEqual(leitura.estado, "ok")
            self.assertAlmostEqual(leitura.cm, 17.15)
            gpio.tx_pulse.assert_not_called()

    def test_mpu6050_le_aceleracao_e_giro_com_sinal(self):
        gpio = Mock(i2c_read_byte_data=Mock(return_value=0x68))
        bloco = struct.pack(">hhhhhhh", 0, -16384, 16384, 0, -131, 0, 262)
        gpio.i2c_read_i2c_block_data.return_value = (14, bloco)
        with ExitStack() as recursos, patch("agilv_pi.hardware.time.sleep"):
            leitura = Mpu6050(gpio, recursos, carregar(PADRAO)["imu"]).ler()
        self.assertEqual(leitura["acel_g"], [0, -1, 1])
        self.assertEqual(leitura["giro_graus_s"], [-1, 0, 2])

    def test_encoder_ativa_pull_up_e_debounce(self):
        gpio = Mock()
        with ExitStack() as recursos:
            enc = Encoder(gpio, 0, recursos, {"gpio": 13, "pulsos_por_volta": None})
            gpio.gpio_claim_alert.assert_called_once_with(0, 13, gpio.RISING_EDGE, gpio.SET_PULL_UP)
            gpio.gpio_set_debounce_micros.assert_called_once_with(0, 13, 250)
            gpio.callback.assert_called_once_with(0, 13, gpio.RISING_EDGE)
            enc.contar()

    def test_ultrassons_filtra_picos_isolados_sem_atrasar_muito_perto(self):
        cfg = {
            "frente": {"trig": None, "echo": None},
            "esquerda": {"trig": None, "echo": None},
            "direita": {"trig": None, "echo": None},
        }
        with ExitStack() as recursos:
            leitor = Ultrassons(Mock(), 0, recursos, cfg)

        # 1. Pico isolado de 74 cm entre leituras de ~198 cm nao derruba a mediana
        saidas = [
            leitor._filtrar("esquerda", Leitura(1.0 + i * 0.1, "ok", cm))
            for i, cm in enumerate((198.0, 74.0, 195.0, 198.0, 168.0))
        ]
        self.assertEqual(saidas[1].cm, 136.0)
        self.assertEqual(saidas[2].cm, 195.0)
        self.assertEqual(saidas[3].cm, 196.5)
        self.assertEqual(saidas[4].cm, 195.0)

        # 2. Uma falha isolada mantem a mediana recente; falhas consecutivas transitam para o erro real
        unica_falha = leitor._filtrar("esquerda", Leitura(1.5, "sem pulso de echo"))
        self.assertEqual(unica_falha.estado, "ok")
        self.assertEqual(unica_falha.cm, 181.5)

        f1 = leitor._filtrar("esquerda", Leitura(1.6, "fora de alcance"))
        f2 = leitor._filtrar("esquerda", Leitura(1.7, "fora de alcance"))
        f3 = leitor._filtrar("esquerda", Leitura(1.8, "fora de alcance"))
        self.assertEqual(f1.estado, "ok")
        self.assertEqual(f2.estado, "fora de alcance")
        self.assertEqual(f3.estado, "fora de alcance")

        # 3. Alerta de proximidade extrema ('muito perto') passa imediatamente
        perto = leitor._filtrar("esquerda", Leitura(1.9, "muito perto", 1.2))
        self.assertEqual(perto.estado, "muito perto")
        self.assertEqual(perto.cm, 1.2)


class Relogio:
    def __init__(self):
        self.agora = 1.0

    def monotonic(self):
        return self.agora

    def sleep(self, segundos):
        self.agora += max(segundos, 0.000001)


class ControleTest(unittest.TestCase):
    def setUp(self):
        self.cfg = carregar(PADRAO)
        self.cfg["garra"].update(aberta_us=[1400, 1600], fechada_us=[1600, 1400])
        self.cfg["coleta"].update(encaixe_min_cm=7, encaixe_max_cm=10)
        self.relogio = Relogio()
        self.distancia = lambda: 50
        self.ponte = Mock()
        self.ultrassons = Mock(atual=self.leituras)
        self.garra = Mock(posicao="indefinida", cfg=self.cfg["garra"])
        self.controle = Controle(self.ponte, self.garra, self.ultrassons, self.cfg)

    def leituras(self):
        instante = (self.relogio.agora // 0.08) * 0.08
        return {
            "frente": Leitura(instante, "ok", self.distancia()),
            "esquerda": Leitura(instante, "fora de alcance"),
            "direita": Leitura(instante, "fora de alcance"),
        }

    def test_leitura_velha_impede_partida(self):
        with patch("agilv_pi.controle.time", self.relogio):
            self.ultrassons.atual = lambda: {"esquerda": Leitura(0, "ok", 50)}
            with self.assertRaisesRegex(Bloqueado, "sem leitura recente"):
                self.controle.manual("w")
        self.ponte.pulso.assert_not_called()

    def test_movimento_para_quando_aparece_obstaculo(self):
        self.distancia = lambda: 50 if self.relogio.agora < 1.06 else 10
        with patch("agilv_pi.controle.time", self.relogio):
            with self.assertRaisesRegex(Bloqueado, "abaixo da folga"):
                self.controle.manual("w")
        self.ponte.pulso.assert_called_once()
        self.ponte.parar.assert_called_once()

    def test_manual_sem_protecao_ignora_ultrassons(self):
        self.ultrassons.atual = Mock(side_effect=AssertionError("ultrassom não deve ser lido"))
        with patch("agilv_pi.controle.time", self.relogio):
            self.controle.manual("w", protegido=False)
        potencia = self.cfg["movimento"]["potencia"]
        passo = self.cfg["movimento"]["passo_s"]
        self.ponte.pulso.assert_called_once_with(potencia, potencia, passo)
        self.ponte.parar.assert_called_once()

    def test_coleta_confirma_tres_leituras_em_reposo(self):
        self.distancia = lambda: 9 if self.ponte.pulso.called else 20
        leituras_na_faixa = []
        frente_nova = self.controle._frente_nova

        def registrar_frente(*args):
            leitura = frente_nova(*args)
            if leitura.cm == 9:
                leituras_na_faixa.append(leitura.instante)
            return leitura

        with patch("agilv_pi.controle.time", self.relogio), patch.object(self.controle, "_frente_nova", registrar_frente):
            self.assertEqual(self.controle.pegar(), 9)
        self.ponte.pulso.assert_called_once()
        self.assertEqual(self.garra.posicionar.call_args_list, [call("aberta"), call("fechada")])
        self.assertEqual(len(leituras_na_faixa), 3)
        self.assertEqual(leituras_na_faixa, sorted(set(leituras_na_faixa)))

    def test_coleta_nao_fecha_se_bloco_avancar_alem_da_faixa(self):
        self.distancia = lambda: 4 if self.ponte.pulso.called else 20
        with patch("agilv_pi.controle.time", self.relogio):
            with self.assertRaisesRegex(Bloqueado, "abaixo da folga"):
                self.controle.pegar()
        self.garra.posicionar.assert_called_once_with("aberta")
        self.ponte.parar.assert_called()


class OperacaoTest(unittest.TestCase):
    def test_sessao_aciona_motor_e_abre_os_dois_servos(self):
        cfg = carregar(PADRAO)
        cfg["ponte_h"].update(habilitacao="jumpers", ena=None, enb=None)
        cfg["garra"].update(aberta_us=[1400, 1600], assentar_s=0.2)
        cfg["movimento"]["passo_s"] = 0.1
        cfg["ultrassons"] = {
            "frente": {"trig": 21, "echo": 20},
            "esquerda": {"trig": 26, "echo": 19},
            "direita": {"trig": 16, "echo": 25},
        }
        validar(cfg)
        gpio = Mock(gpiochip_open=Mock(return_value=0), gpio_read=Mock(return_value=0))
        callbacks = {}
        echos = {item["trig"]: item["echo"] for item in cfg["ultrassons"].values()}

        def registrar(_chip, pino, _borda, callback=None):
            callbacks[pino] = callback
            return Mock()

        def gerar_eco(chip, pino, nivel):
            if nivel == 0 and pino in echos:
                echo = echos[pino]
                callbacks[echo](chip, echo, 1, 2_000_000)
                callbacks[echo](chip, echo, 0, 7_000_000)

        gpio.callback.side_effect = registrar
        gpio.gpio_write.side_effect = gerar_eco
        with (
            patch.dict(sys.modules, {"lgpio": gpio}),
            patch("builtins.input", side_effect=("w", "abrir", "sair")),
            redirect_stdout(StringIO()),
        ):
            self.assertEqual(executar(argumentos(["operar"]), cfg), 0)
        self.assertEqual(gpio.tx_pwm.call_count, 2)
        self.assertEqual(gpio.tx_servo.call_args_list, [
            call(0, 23, 1400, 50, 0, 10),
            call(0, 24, 1600, 50, 0, 10),
        ])
        gpio.gpiochip_close.assert_called_once_with(0)


if __name__ == "__main__":
    unittest.main()
