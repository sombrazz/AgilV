import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock

from agilv_pi.calibracao_imu import (
    AMOSTRAS_REPOUSO,
    CalibradorImu,
    correcao_reta,
    salvar_calibracao_imu,
)
from agilv_pi.configuracao import PADRAO, carregar, validar
from agilv_pi.estacao import Estacao
from agilv_pi.navegacao.odometria import Odometria


class CalibracaoImuTest(unittest.TestCase):
    def test_rejeita_movimento_durante_repouso_e_conclui_dois_passos(self):
        cal = CalibradorImu()
        t = 10.0
        cal.iniciar(t, "completo")
        self.assertTrue(cal.ativa)
        self.assertEqual(cal.etapa, "repouso")

        # 8 amostras iniciais com movimento brusco zeram o buffer de repouso
        for i in range(8):
            t += 0.05
            giro_z = 1.5 if i < 7 else 20.0
            res = cal.amostra(t, {"giro_graus_s": [0.1, -0.2, giro_z], "acel_g": [0.02, -0.01, 0.98]})
            self.assertIsNone(res)
        self.assertEqual(cal.progresso, 0)
        self.assertIn("Movimento", cal.instrucao)

        # 40 amostras paradas concluem o passo 1 e passam para girar_esquerda
        for _ in range(AMOSTRAS_REPOUSO):
            t += 0.05
            res = cal.amostra(t, {"giro_graus_s": [0.4, -0.3, 1.2], "acel_g": [0.05, -0.04, 1.03]})
            self.assertIsNone(res)
        self.assertEqual(cal.etapa, "girar_esquerda")

        # Simula giro anti-horário de ~90 graus com sensor montado de cabeça para baixo (sinal -1 no eixo Z)
        for _ in range(18):
            t += 0.05
            res = cal.amostra(t, {"giro_graus_s": [0.4, -0.3, -98.8], "acel_g": [0.05, -0.04, 1.03]})
            self.assertIsNone(res)

        # Para o AGV por >= 0.65s para finalizar
        resultado = None
        for _ in range(16):
            t += 0.05
            resultado = cal.amostra(t, {"giro_graus_s": [0.4, -0.3, 1.2], "acel_g": [0.05, -0.04, 1.03]})
            if resultado is not None:
                break

        self.assertIsNotNone(resultado)
        self.assertEqual(cal.etapa, "concluida")
        self.assertFalse(cal.ativa)
        self.assertEqual(resultado["eixo_giro"], 2)
        self.assertEqual(resultado["sinal_giro"], -1)
        self.assertAlmostEqual(resultado["bias_giro"][2], 1.2, places=4)
        self.assertAlmostEqual(resultado["bias_acel"][0], 0.05, places=4)
        self.assertAlmostEqual(resultado["bias_acel"][2], 0.03, places=4)

        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "agv.json"
            arq.write_text(Path(PADRAO).read_text(encoding="utf-8"), encoding="utf-8")
            salvar_calibracao_imu(
                arq,
                eixo_giro=resultado["eixo_giro"],
                bias_giro=resultado["bias_giro"],
                bias_acel=resultado["bias_acel"],
                sinal_giro=resultado["sinal_giro"],
            )
            cfg = carregar(arq)
            self.assertEqual(cfg["imu"]["eixo_giro"], 2)
            self.assertEqual(cfg["tabuleiro"]["sinal_giro"], -1)
            self.assertAlmostEqual(cfg["imu"]["bias_giro"][2], 1.2, places=4)

    def test_validacao_rejeita_bias_fora_do_intervalo(self):
        cfg = carregar(PADRAO)
        cfg["imu"]["bias_giro"] = [0.0, 0.0, 80.0]
        with self.assertRaises(ValueError):
            validar(cfg)


class CorrecaoRetaTest(unittest.TestCase):
    def test_frente_e_re_corrigem_desvio_mesmo_em_potencia_maxima(self):
        # Andando para frente a 100%, desviou para a direita (erro positivo = virar à esquerda)
        esq, dir_ = correcao_reta(1, 1.0, 8.0, 0.0)
        self.assertEqual(dir_, 1.0)
        self.assertLess(esq, dir_)
        self.assertGreater(esq, 0.4)

        # Andando para frente a 100%, desviou para a esquerda (erro negativo = virar à direita)
        esq, dir_ = correcao_reta(1, 1.0, -8.0, 0.0)
        self.assertEqual(esq, 1.0)
        self.assertLess(dir_, esq)

        # Dando ré a 100%, erro positivo (precisa girar à esquerda => dir_ mais forte que esq)
        esq, dir_ = correcao_reta(-1, 1.0, 8.0, 0.0)
        self.assertEqual(esq, -1.0)
        self.assertGreater(dir_, esq)

        # Zona morta mantém potência igual
        self.assertEqual(correcao_reta(1, 0.75, 0.2, 0.5), (0.75, 0.75))

    def test_estacao_trava_rumo_alvo_e_corrige_potencias_no_segurar_w(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.stop = threading.Event()
        estacao.fim = threading.Event()
        estacao.falha = None
        estacao.acao = None
        estacao.aviso = ""
        estacao.modo = "manual"
        estacao.referenciado = True
        estacao.worker = None
        estacao.segurando = False
        estacao.segurar_ate = 0.0
        estacao.segurar_seq = 0
        estacao.estabilizar_reto = True
        estacao.rumo_alvo = None
        estacao.calibrador = CalibradorImu()
        estacao.odom = Odometria(7.5, 1, 0.0)
        estacao.odom.pose[:] = [0.0, 0.0, 90.0]
        estacao.pose = estacao.odom.pose
        estacao.dados = {"gyro": 0.0}
        estacao.controle = Mock()
        estacao.controle.mov = {"potencia": 1.0}

        estacao.comando("segurar w")
        self.assertEqual(estacao.rumo_alvo, 90.0)
        estacao.controle.dirigir_potencias.assert_called_with(1.0, 1.0)

        # Simula desvio para 82° (erro = +8°, precisa corrigir para a esquerda)
        estacao.pose[2] = 82.0
        estacao.aplicar_segurar("w", 0.0)
        esq, dir_ = estacao.controle.dirigir_potencias.call_args[0]
        self.assertEqual(dir_, 1.0)
        self.assertLess(esq, dir_)

        estacao.comando("stop")
        self.assertIsNone(estacao.rumo_alvo)
        if estacao.worker:
            estacao.worker.join(timeout=1)


if __name__ == "__main__":
    unittest.main()
