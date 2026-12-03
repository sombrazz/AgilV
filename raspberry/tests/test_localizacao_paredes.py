import math
import threading
import time
import unittest
from unittest.mock import Mock, patch

from agilv_pi.controle import Bloqueado
from agilv_pi.estacao import Estacao
from agilv_pi.hardware import Encoder, Leitura
from agilv_pi.navegacao.localizacao_paredes import LocalizadorParedes
from agilv_pi.navegacao.missao import Navegador
from agilv_pi.navegacao.tabuleiro import TAMANHO_CM, Tabuleiro, deslocar


SENSORES = {"frente": [10, 1], "esquerda": [2, 8], "direita": [1, -7]}
ANGULOS = {"frente": 0, "esquerda": 90, "direita": -90}


def ecos_das_paredes(pose, agora):
    x, y, rumo = pose
    angulo = math.radians(rumo)
    cos, sen = math.cos(angulo), math.sin(angulo)
    ecos = {}
    for lado, (ox, oy) in SENSORES.items():
        sx, sy = x + ox * cos - oy * sen, y + ox * sen + oy * cos
        direcao = (rumo + ANGULOS[lado]) % 360
        cm = {0: TAMANHO_CM - sx, 90: TAMANHO_CM - sy, 180: sx, 270: sy}[direcao]
        ecos[lado] = Leitura(agora, "ok", cm)
    return ecos


class LocalizacaoParedesTest(unittest.TestCase):
    def test_localiza_com_os_tres_offsets_nos_quatro_rumos(self):
        localizador = LocalizadorParedes(SENSORES)
        for rumo in (0, 90, 180, 270):
            with self.subTest(rumo=rumo):
                ecos = ecos_das_paredes((53, 67, rumo), 10)
                x, y = localizador.medir((51, 70, rumo), rumo, ecos, 10)
                self.assertAlmostEqual(x, 53)
                self.assertAlmostEqual(y, 67)

    def test_recusa_eco_antigo_e_laterais_incompativeis(self):
        localizador = LocalizadorParedes(SENSORES)
        pose = (53, 67, 0)
        ecos = ecos_das_paredes(pose, 10)
        with self.assertRaisesRegex(Bloqueado, "sem leitura recente"):
            localizador.medir(pose, 0, ecos, 11)
        with self.assertRaisesRegex(Bloqueado, "após alinhar"):
            localizador.medir(pose, 0, ecos, 10.1, depois=10.01)
        ecos["esquerda"] = Leitura(10, "ok", 20)
        with self.assertRaisesRegex(Bloqueado, "ecos laterais"):
            localizador.medir(pose, 0, ecos, 10)

    def test_recusa_eco_frontal_que_nao_corresponde_a_parede(self):
        localizador = LocalizadorParedes(SENSORES)
        pose = (62, 67, 0)
        ecos = ecos_das_paredes((65, 67, 0), 10)
        ecos["frente"] = Leitura(10, "ok", 10)
        with self.assertRaisesRegex(Bloqueado, "não confirmam a posição"):
            localizador.medir(pose, 0, ecos, 10)

    def test_encoder_desativado_nao_abre_gpio(self):
        gpio, recursos = Mock(), Mock()
        encoder = Encoder(gpio, 0, recursos, {"gpio": None, "pulsos_por_volta": 8})
        self.assertEqual(encoder.contar(), 0)
        self.assertIsNone(encoder.pulsos_por_volta)
        self.assertEqual(gpio.mock_calls, [])
        self.assertEqual(recursos.mock_calls, [])

    def test_recusa_referenciar_com_parede_fora_do_alcance(self):
        estacao = Estacao.__new__(Estacao)
        estacao.tabuleiro = Tabuleiro()
        estacao.dimensoes = (18, 12.5, 2.83)
        estacao.localizador_paredes = LocalizadorParedes(SENSORES)
        estacao.us = Mock()
        estacao.us.atual.return_value = {"esquerda": Leitura(time.monotonic(), "fora de alcance")}
        estacao.reiniciar_mapa = Mock()
        estacao.referenciado = True
        with self.assertRaisesRegex(ValueError, "fora de alcance"):
            estacao.referenciar("C3", "E")
        self.assertFalse(estacao.referenciado)
        estacao.reiniciar_mapa.assert_not_called()

    def test_recusa_a1_antes_de_consultar_os_ultrassons(self):
        estacao = Estacao.__new__(Estacao)
        estacao.tabuleiro = Tabuleiro()
        estacao.dimensoes = (18, 12.5, 2.83)
        estacao.localizador_paredes = LocalizadorParedes(SENSORES)
        estacao.us = Mock()
        with self.assertRaisesRegex(ValueError, "A1.*22 cm"):
            estacao.referenciar("A1", "E")
        estacao.us.atual.assert_not_called()

    def estacao_para_detectar(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock, estacao.fim = threading.RLock(), threading.Event()
        estacao.modo, estacao.acao, estacao.falha = "assistido", None, None
        estacao.pronto_tabuleiro, estacao.referenciado, estacao.dados = True, True, {}
        estacao.tabuleiro = Tabuleiro()
        estacao.dimensoes = (18, 12.5, 2.83)
        estacao.localizador_paredes = LocalizadorParedes(SENSORES)
        estacao.us, estacao.controle = Mock(), Mock()
        estacao.reiniciar_mapa = Mock()
        return estacao

    def test_comando_auto_referencia_coordenadas_medidas_sem_mover_o_agv(self):
        estacao = self.estacao_para_detectar()
        estacao.us.atual.side_effect = [
            ecos_das_paredes((53, 67, 90), 10.1),
            ecos_das_paredes((54, 68, 90), 10.3),
        ]
        with patch("agilv_pi.estacao.time.monotonic", side_effect=(10, 10.2, 10.4)):
            estacao.comando("referencia auto N")
        estacao.reiniciar_mapa.assert_called_once_with(53.5, 67.5, 90)
        self.assertEqual(estacao.tabuleiro.casa((53.5, 67.5)), "C4")
        self.assertTrue(estacao.referenciado)
        self.assertEqual(estacao.controle.mock_calls, [])

    def test_comando_auto_recusa_ecos_instaveis_e_posicao_sem_folga(self):
        casos = [((53, 67), (57, 67), "ecos variaram"),
                 ((12, 12), (12, 12), "não tem folga")]
        for inicio, fim, mensagem in casos:
            with self.subTest(mensagem=mensagem):
                estacao = self.estacao_para_detectar()
                estacao.us.atual.side_effect = [
                    ecos_das_paredes((*inicio, 0), 10.1),
                    ecos_das_paredes((*fim, 0), 10.3),
                ]
                with patch("agilv_pi.estacao.time.monotonic", side_effect=(10, 10.2, 10.4)):
                    with self.assertRaisesRegex(ValueError, mensagem):
                        estacao.comando("referencia auto E")
                self.assertFalse(estacao.referenciado)
                estacao.reiniciar_mapa.assert_not_called()

    def test_coleta_e_entrega_com_ecos_apenas_das_paredes(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.stop, estacao.fim = threading.Event(), threading.Event()
        estacao.tabuleiro = Tabuleiro(rotas_cardinais=True)
        estacao.localizador_paredes = LocalizadorParedes(SENSORES)
        estacao.dimensoes = (18, 12.5, 2.83)
        estacao.pose = [*estacao.tabuleiro.centro("C3"), 0]
        estacao.pose_recente = lambda: tuple(estacao.pose)
        estacao.escala, estacao.distancia_cm = None, 0
        estacao.dados = {}
        estacao.atualizar_trilha = Mock()
        estacao.fase_missao = Mock()
        estacao.marcha = Mock(wraps=estacao.marcha)
        estacao.encoder = Mock()
        estacao.encoder.contar.side_effect = AssertionError("A missão consultou o encoder.")
        controle = Mock(coleta={"potencia": 0.30}, mov={"folga_frente_cm": 25})
        estacao.controle = controle
        estacao.us = controle.ultrassons
        controle.garra.posicao = "aberta"
        real = estacao.pose.copy()
        cubo = estacao.tabuleiro.centro("D5")
        alcance = estacao.dimensoes[1]

        def ecos(*, bruto):
            self.assertTrue(bruto)
            return ecos_das_paredes(real, time.monotonic())

        def passo(comando, duracao, transportando, supervisionar):
            if not supervisionar():
                return
            if comando in ("a", "d"):
                real[2] = estacao.pose[2] = (real[2] + (90 if comando == "a" else -90)) % 360
            else:
                eixo = 0 if real[2] in (0, 180) else 1
                real[eixo] += 1 if real[2] in (0, 90) else -1
            supervisionar()

        def posicionar(posicao):
            if posicao == "fechada":
                garra = deslocar(real[:2], real[2], alcance)
                self.assertLessEqual(math.dist(garra, cubo), 2)
            controle.garra.posicao = posicao

        controle.garra.posicionar.side_effect = posicionar
        controle.passo_navegacao.side_effect = passo
        estacao.us.atual.side_effect = ecos
        with patch.object(estacao.fim, "wait"), patch("agilv_pi.navegacao.missao.time.sleep"):
            estacao.entregar("D5", "F6")
        self.assertEqual(estacao.fase_missao.call_args.args, ("entregue",))
        self.assertEqual(controle.garra.posicao, "aberta")
        controle.pegar.assert_not_called()
        self.assertGreater(estacao.distancia_cm, 50)

    def test_nao_fecha_garra_fora_do_centro_previsto_do_cubo(self):
        tabuleiro = Tabuleiro(rotas_cardinais=True)
        cx, cy = tabuleiro.centro("D5")
        alvo = (cx - 12.5, cy)
        pose = (alvo[0], alvo[1] + 3, 0)
        controle = Mock()
        navegador = Navegador(controle, tabuleiro, (18, 12.5, 2.83), Mock(return_value=pose),
                              Mock(), localizar=Mock(return_value=pose))
        navegador.andar = Mock()
        with self.assertRaisesRegex(Bloqueado, "posição da garra"):
            navegador.coletar(alvo, 0, "D5")
        controle.garra.posicionar.assert_not_called()
