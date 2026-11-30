import math
import threading
import time
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, call, patch

from agilv_pi.configuracao import PADRAO, carregar
from agilv_pi.controle import Bloqueado
from agilv_pi.estacao import Estacao
from agilv_pi.hardware import Leitura
from agilv_pi.navegacao.missao import Navegador
from agilv_pi.navegacao.odometria import Odometria
from agilv_pi.navegacao.tabuleiro import Tabuleiro, deslocar


class TabuleiroTest(unittest.TestCase):
    def test_arquivo_padrao_valido_e_arena_de_150_cm(self):
        cfg = carregar(PADRAO)["tabuleiro"]
        arena = Tabuleiro(cfg["divisoes"], cfg["bloqueadas"])
        self.assertEqual(arena.centro(" a1 "), (9.375, 9.375))
        self.assertEqual(arena.casa((149.99, 149.99)), "H8")
        self.assertIsNone(arena.casa((150, 0)))
        with self.assertRaises(ValueError):
            arena.centro("A9")

    def test_rota_contorna_casas_bloqueadas(self):
        arena = Tabuleiro(bloqueadas=["D4", "D5"])
        inicio, fim = arena.centro("B4"), arena.centro("F4")
        self.assertFalse(arena.segmento(inicio, fim, 10))
        rota = arena.rota(inicio, fim, 10)
        self.assertGreater(len(rota), 1)
        self.assertTrue(all(arena.segmento(a, b, 10) for a, b in zip([inicio, *rota], rota)))
        self.assertEqual(rota[-1], fim)

    def test_d5_para_a1_termina_com_o_bloco_no_centro(self):
        arena = Tabuleiro()
        plano = arena.planejar(arena.centro("C3"), "D5", "A1", 13, 24, 3, aproximacao=25)
        estimado = deslocar(plano.ponto_entrega, plano.rumo_entrega, 24)
        self.assertAlmostEqual(math.dist(estimado, arena.centro("A1")), 0)
        self.assertNotEqual(arena.casa(plano.ponto_entrega), "A1")

    def test_destino_inseguro_eh_rejeitado(self):
        arena = Tabuleiro(bloqueadas=["A1"])
        with self.assertRaisesRegex(ValueError, "casas livres"):
            arena.planejar(arena.centro("C3"), "D5", "A1", 13, 24, 3)


class OdometriaTest(unittest.TestCase):
    def test_descarta_pulsos_de_giro_e_aplica_referencia(self):
        odom = Odometria(0.5, -1, 2)
        odom.referenciar(25, 50, 0, 10, 100)
        odom.atualizar(10.5, 120, 2, 1)
        self.assertEqual(odom.pose, [35, 50, 0])
        odom.atualizar(11.5, 145, -88, 0)
        self.assertEqual(odom.pose, [35, 50, 90])
        odom.atualizar(12, 155, 2, 1)
        self.assertAlmostEqual(odom.pose[0], 35)
        self.assertAlmostEqual(odom.pose[1], 55)


class MissaoTest(unittest.TestCase):
    def test_comanda_coleta_transporte_e_solta_em_a1(self):
        arena = Tabuleiro()
        inicio = arena.centro("C3")
        plano = arena.planejar(inicio, "D5", "A1", 13, 24, 3, aproximacao=25)
        pose = [*inicio, 0]
        fases = []
        controle = Mock(coleta={"encaixe_min_cm": 2, "encaixe_max_cm": 4})
        controle.garra.posicao = "aberta"

        def passo(comando, duracao, transportando, supervisionar):
            self.assertLessEqual(duracao, 0.085)
            if not supervisionar():
                return
            if comando in ("a", "d"):
                pose[2] += 3 if comando == "a" else -3
            else:
                pose[:2] = deslocar(pose[:2], pose[2], 1)
            supervisionar()

        def pegar(supervisionar, confirmar_encaixe):
            pose[:2] = plano.ponto_coleta
            supervisionar()
            confirmar_encaixe()
            controle.garra.posicionar("fechada")

        controle.passo_navegacao.side_effect = passo
        controle.pegar.side_effect = pegar
        controle.ultrassons.atual.side_effect = lambda: {
            "frente": Leitura(time.monotonic(), "ok", math.dist(pose[:2], plano.ponto_coleta) + 3),
        }
        navegador = Navegador(controle, arena, (13, 24, 3), lambda: tuple(pose), nullcontext)
        with patch("agilv_pi.navegacao.missao.time.sleep"):
            navegador.executar(plano, "D5", "A1", fases.append)
        self.assertEqual(fases, ["coletando", "transportando", "soltando", "entregue"])
        self.assertEqual(controle.garra.posicionar.call_args_list, [call("fechada"), call("aberta")])
        self.assertEqual(arena.casa(deslocar(pose[:2], pose[2], 24)), "A1")

    def test_eco_incompativel_impede_coleta(self):
        controle = Mock(coleta={"encaixe_min_cm": 2, "encaixe_max_cm": 4})
        controle.ultrassons.atual.return_value = {"frente": Leitura(time.monotonic(), "ok", 60)}
        navegador = Navegador(controle, Tabuleiro(), (13, 24, 3), lambda: (50, 50, 0), nullcontext)
        with self.assertRaisesRegex(Bloqueado, "não corresponde"):
            navegador.coletar((70, 50), 0, "F3")
        controle.pegar.assert_not_called()

    def test_api_recusa_missao_sem_pose_referenciada(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock, estacao.fim = threading.RLock(), threading.Event()
        estacao.falha = estacao.acao = None
        estacao.modo = "assistido"
        estacao.pronto_tabuleiro, estacao.referenciado, estacao.dados = True, False, {}
        with self.assertRaisesRegex(ValueError, "Referencie a pose"):
            estacao.comando("entregar D5 A1")

    def test_navegador_aceita_encoder_de_7_5_cm_por_pulso(self):
        cfg = carregar(PADRAO)
        self.assertEqual(cfg["tabuleiro"]["cm_por_pulso"], 7.5)
        self.assertEqual(cfg["tabuleiro"]["raio_chassi_cm"], 10.5)
        pose = [50.0, 50.0, 0.0]
        controle = Mock()

        def passo(comando, _duracao, _transportando, supervisionar):
            if comando == "w" and supervisionar():
                pose[0] += 7.5
            supervisionar()

        controle.passo_navegacao.side_effect = passo
        navegador = Navegador(controle, Tabuleiro(), (10.5, 20, 3), lambda: tuple(pose), nullcontext, escala=7.5)
        navegador.andar((64.0, 50.0), rumo=0)
        self.assertEqual(pose[0], 65.0)
