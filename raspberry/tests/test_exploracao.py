import math
import threading
import time
import unittest
from contextlib import nullcontext
from unittest.mock import Mock, patch

from agilv_pi.estacao import Estacao
from agilv_pi.hardware import Leitura
from agilv_pi.navegacao.exploracao import Explorador, MapaExploracao
from agilv_pi.navegacao.tabuleiro import deslocar, vetor


class ExploracaoTest(unittest.TestCase):
    def test_estacao_seleciona_missao_e_inicia_mapa_novo(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock, estacao.fim, estacao.stop = threading.RLock(), threading.Event(), threading.Event()
        estacao.falha = estacao.acao = None
        estacao.controle = Mock()
        estacao.controle.garra.posicao = "aberta"
        estacao.pronto_exploracao, estacao.referenciado, estacao.dados = True, True, {}
        estacao.livre = set()
        estacao.reiniciar_mapa, estacao.explorar = Mock(), Mock()
        estacao.comando("tabuleiro")
        self.assertEqual(estacao.modo, "assistido")
        estacao.comando("missao")
        estacao.comando("start")
        estacao.worker.join(1)
        estacao.reiniciar_mapa.assert_called_once_with(0, 0, 0)
        estacao.explorar.assert_called_once_with()
        self.assertFalse(estacao.referenciado)

    def test_retorna_por_passagens_para_alcancar_outra_fronteira(self):
        mapa = MapaExploracao()
        mapa.passagens = {(0, 0): [(1, 0), (0, 1)], (1, 0): [(0, 0)]}
        self.assertEqual(mapa.proximo_passo((1, 0), 2), (0, 0))
        mapa.ocupadas.add((0, 1))
        self.assertIsNone(mapa.proximo_passo((1, 0), 2))

    def test_eco_ausente_nao_marca_corredor_transitavel(self):
        controle = Mock(mov={"folga_frente_cm": 15})
        controle._frente_nova.return_value = Leitura(time.monotonic(), "sem pulso de echo")
        explorar = Explorador(controle, 10, lambda: (0, 0, 0), nullcontext, Mock())
        explorar.navegador = Mock()
        self.assertEqual(explorar.executar(), "sem_passagens")
        self.assertEqual(explorar.mapa.livres, {(0, 0)})
        explorar.navegador.andar.assert_not_called()

    def test_percorre_corredor_e_mapeia_paredes_com_pose_simulada(self):
        pose = [0.0, 0.0, 0.0]
        controle = Mock(mov={"folga_frente_cm": 15})

        def frente(*_):
            x, y, rumo = pose
            ux, uy = vetor(rumo)
            dx = ((47 if ux > 0 else -32) - x) / ux if abs(ux) > 1e-6 else math.inf
            dy = ((25 if uy > 0 else -25) - y) / uy if abs(uy) > 1e-6 else math.inf
            return Leitura(time.monotonic(), "ok", min(dx, dy))

        def mover(cmd, _duracao, _carga, supervisionar):
            if supervisionar():
                if cmd == "w":
                    pose[:2] = deslocar(pose[:2], pose[2], 1)
                else:
                    pose[2] += 3 if cmd == "a" else -3

        controle._frente_nova.side_effect = frente
        controle.passo_navegacao.side_effect = mover
        publicar = Mock()
        explorador = Explorador(controle, 10, lambda: tuple(pose), nullcontext, publicar)
        with patch("agilv_pi.navegacao.missao.time.sleep"):
            self.assertEqual(explorador.executar(), "sem_passagens")
        self.assertEqual(set(explorador.mapa.passagens), {(0, 0), (1, 0)})
        self.assertIn((3, 0), explorador.mapa.ocupadas)
        self.assertGreater(publicar.call_count, 4)
