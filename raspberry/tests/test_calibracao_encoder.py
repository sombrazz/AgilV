import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

from agilv_pi.calibracao_encoder import CalibradorEncoder, salvar_calibracao_encoder
from agilv_pi.calibracao_imu import correcao_reta
from agilv_pi.configuracao import PADRAO, carregar
from agilv_pi.controle import Bloqueado
from agilv_pi.estacao import Estacao
from agilv_pi.hardware import Leitura
from agilv_pi.navegacao.odometria import Odometria


class SimUltrassons:
    def __init__(self, tempo_fn, leitor_cm_fn):
        self._tempo = tempo_fn
        self._leitor_cm = leitor_cm_fn

    def atual(self):
        agora = self._tempo[0]
        cm = self._leitor_cm()
        if cm is None:
            return {"frente": Leitura(agora, "fora de alcance")}
        return {"frente": Leitura(agora, "ok", cm)}


class CalibracaoEncoderTest(unittest.TestCase):
    def _ambiente(self, *, cm_fn, ticks_fn, rumo=0.0):
        t = [10.0]
        parado = [False]

        def dormir(dt):
            t[0] += dt

        def relogio():
            return t[0]

        controle = Mock()
        controle.garra = Mock()
        controle.garra.posicao = "aberta"
        controle.garra.cfg = {"aberta_us": [1100, 1900], "fechada_us": [1500, 1500]}
        controle.mov = {"potencia": 1.0}
        controle.coleta = {"potencia": 0.85}
        controle.ultrassons = SimUltrassons(t, cm_fn)

        def conferir():
            if parado[0]:
                raise Bloqueado("Parada solicitada.")

        controle.conferir_parada.side_effect = conferir

        encoder = Mock()
        encoder.contar.side_effect = ticks_fn

        @contextmanager
        def marcha_ctx(_sentido):
            yield

        return t, parado, dormir, relogio, controle, encoder, marcha_ctx, lambda: rumo

    def test_calibra_escala_pelo_ultrassom_e_persiste_no_config(self):
        cm_atual = [90.0]
        ticks = [10]
        em_movimento = [False]

        def drive_hook(_e, _d):
            em_movimento[0] = True
            if cm_atual[0] > 24.0:
                cm_atual[0] = max(24.0, cm_atual[0] - 6.0)
                ticks[0] += 2

        t, _parado, dormir, relogio, controle, encoder, marcha_ctx, ler_rumo = self._ambiente(
            cm_fn=lambda: cm_atual[0],
            ticks_fn=lambda: ticks[0],
        )
        controle.dirigir_potencias.side_effect = drive_hook

        cal = CalibradorEncoder()
        res = cal.executar(
            controle,
            encoder,
            marcha_ctx,
            ler_rumo,
            lambda: 0.0,
            correcao_reta,
            dormir=dormir,
            relogio=relogio,
        )

        self.assertEqual(cal.etapa, "concluida")
        self.assertFalse(cal.ativa)
        self.assertEqual(res["d0_cm"], 90.0)
        self.assertEqual(res["d1_cm"], 24.0)
        self.assertEqual(res["distancia_cm"], 66.0)
        self.assertEqual(res["pulsos"], 22)
        self.assertAlmostEqual(res["cm_por_pulso"], 3.0, places=3)
        self.assertTrue(em_movimento[0])
        controle.ponte.parar.assert_called()

        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "agv.json"
            arq.write_text(Path(PADRAO).read_text(encoding="utf-8"), encoding="utf-8")
            salvar_calibracao_encoder(arq, cm_por_pulso=res["cm_por_pulso"])
            cfg = carregar(arq)
            self.assertAlmostEqual(cfg["tabuleiro"]["cm_por_pulso"], 3.0, places=3)

    def test_diagnostica_zero_pulsos_quando_ultrassom_detecta_avanco(self):
        cm_atual = [90.0]

        def drive_hook(_e, _d):
            cm_atual[0] = max(24.0, cm_atual[0] - 6.0)

        _t, _parado, dormir, relogio, controle, encoder, marcha_ctx, ler_rumo = self._ambiente(
            cm_fn=lambda: cm_atual[0],
            ticks_fn=lambda: 10,
        )
        controle.dirigir_potencias.side_effect = drive_hook

        cal = CalibradorEncoder()
        with self.assertRaisesRegex(Bloqueado, "0 pulsos.*GPIO 13"):
            cal.executar(
                controle,
                encoder,
                marcha_ctx,
                ler_rumo,
                lambda: 0.0,
                correcao_reta,
                dormir=dormir,
                relogio=relogio,
            )
        self.assertEqual(cal.etapa, "erro")
        self.assertFalse(cal.ativa)

    def test_rejeita_parede_muito_proxima_sem_acionar_motores(self):
        _t, _parado, dormir, relogio, controle, encoder, marcha_ctx, ler_rumo = self._ambiente(
            cm_fn=lambda: 35.0,
            ticks_fn=lambda: 0,
        )

        cal = CalibradorEncoder()
        with self.assertRaisesRegex(Bloqueado, "muito próxima"):
            cal.executar(
                controle,
                encoder,
                marcha_ctx,
                ler_rumo,
                lambda: 0.0,
                correcao_reta,
                dormir=dormir,
                relogio=relogio,
            )
        controle.dirigir_potencias.assert_not_called()
        self.assertEqual(cal.etapa, "erro")

    def test_detecta_chassi_sem_avanco_real(self):
        _t, _parado, dormir, relogio, controle, encoder, marcha_ctx, ler_rumo = self._ambiente(
            cm_fn=lambda: 90.0,
            ticks_fn=lambda: 5,
        )

        cal = CalibradorEncoder()
        with self.assertRaisesRegex(Bloqueado, "Sem avanço real"):
            cal.executar(
                controle,
                encoder,
                marcha_ctx,
                ler_rumo,
                lambda: 0.0,
                correcao_reta,
                dormir=dormir,
                relogio=relogio,
            )
        controle.ponte.parar.assert_called()
        self.assertEqual(cal.etapa, "erro")

    def test_cancelamento_para_motores_e_volta_para_inativa(self):
        cm_atual = [90.0]
        passos = [0]
        _t, parado, dormir, relogio, controle, encoder, marcha_ctx, ler_rumo = self._ambiente(
            cm_fn=lambda: cm_atual[0],
            ticks_fn=lambda: passos[0],
        )

        def drive_hook(_e, _d):
            passos[0] += 1
            cm_atual[0] -= 4.0
            if passos[0] >= 3:
                parado[0] = True

        controle.dirigir_potencias.side_effect = drive_hook

        cal = CalibradorEncoder()
        with self.assertRaisesRegex(Bloqueado, "Parada solicitada"):
            cal.executar(
                controle,
                encoder,
                marcha_ctx,
                ler_rumo,
                lambda: 0.0,
                correcao_reta,
                dormir=dormir,
                relogio=relogio,
            )
        self.assertEqual(cal.etapa, "inativa")
        self.assertFalse(cal.ativa)
        controle.ponte.parar.assert_called()

    def test_estacao_atualiza_escala_odometria_e_config_ao_concluir(self):
        with tempfile.TemporaryDirectory() as tmp:
            arq = Path(tmp) / "agv.json"
            arq.write_text(Path(PADRAO).read_text(encoding="utf-8"), encoding="utf-8")

            estacao = Estacao.__new__(Estacao)
            estacao.lock = threading.RLock()
            estacao.stop = threading.Event()
            estacao.fim = threading.Event()
            estacao.falha = None
            estacao.acao = "calibrar_encoder"
            estacao.aviso = ""
            estacao.modo = "manual"
            estacao.escala = 7.5
            estacao.dimensoes = (10.5, None, None)
            estacao.pronto_exploracao = True
            estacao.pronto_tabuleiro = False
            estacao.referenciado = False
            estacao.marcha_missao = 0
            estacao.caminho_config = arq
            estacao.livre, estacao.ocupado, estacao.trilha = set(), set(), []
            estacao.cubo_missao = None
            estacao._visao = None
            estacao.distancia_cm = 12.0
            estacao.ticks_inicio_mapa = 0
            estacao.dados = {"ticks": 25, "gyro": 0.0}
            estacao.odom = Odometria(7.5, 1, 0.0)
            estacao.pose = estacao.odom.pose
            estacao.encoder = Mock()
            estacao.encoder.contar.return_value = 25
            estacao.controle = Mock()
            estacao.controle.garra.cfg = {"aberta_us": [1100, 1900], "fechada_us": [1500, 1500]}
            estacao.controle.coleta = {"encaixe_min_cm": 2, "encaixe_max_cm": 6}
            estacao.calibrador_encoder = Mock()
            estacao.calibrador_encoder.executar.return_value = {
                "cm_por_pulso": 2.5,
                "distancia_cm": 50.0,
                "pulsos": 20,
                "d0_cm": 80.0,
                "d1_cm": 30.0,
            }

            estacao.calibrar_encoder()

            self.assertEqual(estacao.escala, 2.5)
            self.assertEqual(estacao.odom.escala, 2.5)
            self.assertEqual(estacao.distancia_cm, 0.0)
            self.assertEqual(estacao.ticks_inicio_mapa, 25)
            self.assertEqual(carregar(arq)["tabuleiro"]["cm_por_pulso"], 2.5)


if __name__ == "__main__":
    unittest.main()
