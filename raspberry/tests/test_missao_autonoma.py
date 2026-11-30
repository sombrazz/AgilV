import json
import math
import threading
import time
import unittest
from contextlib import nullcontext
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, call, patch

from agilv_pi.calibracao_imu import correcao_reta
from agilv_pi.configuracao import PADRAO, carregar
from agilv_pi.controle import Controle
from agilv_pi.estacao import Estacao
from agilv_pi.hardware import Leitura
from agilv_pi.navegacao.missao_autonoma import MissaoAutonoma, selecionar_cubo
from agilv_pi.navegacao.odometria import erro_angular
from agilv_pi.navegacao.tabuleiro import deslocar
from agilv_pi.painel import Handler


class HandlerSilencioso(Handler):
    def log_message(self, *_):
        pass


class MissaoAutonomaTest(unittest.TestCase):
    def test_ignora_folga_lateral_baixa_em_passo_navegacao_e_explora_aberto(self):
        cfg = carregar(PADRAO)
        cfg["coleta"].update(potencia=0.85)
        cfg["movimento"].update(folga_frente_cm=25, folga_lateral_cm=15)
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        agora = time.monotonic()
        ultrassons = Mock()
        ultrassons.atual.return_value = {
            "frente": Leitura(agora, "ok", 90.0),
            "esquerda": Leitura(agora, "ok", 80.0),
            "direita": Leitura(agora, "ok", 4.9),
        }
        controle = Controle(ponte, garra, ultrassons, cfg)
        chamadas = []
        with patch("agilv_pi.controle.time.sleep"):
            controle.passo_navegacao("a", 0.05, False, lambda: (chamadas.append(1) or len(chamadas) == 1))
            controle.passo_navegacao("w", 0.05, False, lambda: True)
        self.assertEqual(ponte.pulso.call_count, 2)

    def test_ciclo_completo_explora_alinha_coleta_e_retorna_para_origem(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)

        pose = [0.0, 0.0, 0.0]
        cubo_pos = (45.0, 0.0)
        segurando = [False]
        ponte = Mock()
        garra = Mock(posicao="fechada", cfg=cfg["garra"])

        def posicionar_garra(pos):
            garra.posicao = pos
            segurando[0] = pos == "fechada"

        garra.posicionar.side_effect = posicionar_garra

        def ler_frente():
            d_cubo = math.dist(pose[:2], cubo_pos)
            # Parede atras a 20 cm se virado para 180; livre em frente e cubo a frente
            ang = pose[2] % 360
            if not segurando[0] and abs(erro_angular(0.0, ang)) < 20.0:
                return Leitura(time.monotonic(), "ok", max(3.0, d_cubo))
            if abs(erro_angular(180.0, ang)) < 25.0 and not segurando[0]:
                return Leitura(time.monotonic(), "ok", 35.0)
            return Leitura(time.monotonic(), "ok", 80.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 60.0),
            "direita": Leitura(time.monotonic(), "ok", 4.9),
        }

        def pulso(esq, dir_, _dur):
            if esq < 0 and dir_ > 0:
                pose[2] = (pose[2] + 15.0) % 360
            elif esq > 0 and dir_ < 0:
                pose[2] = (pose[2] - 15.0) % 360

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 6.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -5.0)
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 15.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 15.0) % 360

        ponte.pulso.side_effect = pulso
        ponte.dirigir.side_effect = dirigir

        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        def ler_visao(**_kwargs):
            if segurando[0]:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            dx = cubo_pos[0] - pose[0]
            dy = cubo_pos[1] - pose[1]
            dist = math.hypot(dx, dy)
            if dist > 120.0:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            ang_cubo = math.degrees(math.atan2(dy, dx))
            diff = erro_angular(pose[2], ang_cubo)
            if abs(diff) > 32.0:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            erro_h = max(-0.95, min(0.95, diff / 30.0))
            cx = 320.0 + erro_h * 320.0
            tam = max(24.0, min(190.0, 2400.0 / max(dist, 8.0)))
            y2 = min(460.0, 260.0 + tam)
            return {
                "pronto": True,
                "largura": 640,
                "altura": 480,
                "deteccoes": [{
                    "forma": "cubo",
                    "classe_original": "cube",
                    "confianca": 0.94,
                    "bbox": [cx - tam / 2, y2 - tam, cx + tam / 2, y2],
                }],
            }

        fases = []
        publicados = []

        def publicar(mapa, *, fase=None, cubo=None, atualizar_cubo=False):
            if fase and (not fases or fases[-1] != fase):
                fases.append(fase)
            publicados.append((fase, cubo, atualizar_cubo))

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            publicar,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            ler_gyro=lambda: 0.0,
            escala=7.5,
        )

        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            resultado = missao.executar()

        self.assertEqual(resultado, "done")
        self.assertEqual(garra.posicionar.call_args_list, [call("aberta"), call("fechada"), call("aberta")])
        self.assertIn("explorando", fases)
        self.assertIn("align", fases)
        self.assertIn("coletando", fases)
        self.assertIn("return", fases)
        self.assertIn("soltando", fases)
        self.assertLess(math.dist(pose[:2], (0.0, 0.0)), 18.0)

    def test_oclusao_pelo_deck_frontal_aciona_avanco_final_e_fecha_garra(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0)
        cfg["coleta"].update(potencia=0.85)
        pose = [15.0, 0.0, 0.0]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        garra.posicionar.side_effect = lambda pos: setattr(garra, "posicao", pos)
        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": Leitura(time.monotonic(), "ok", 18.0),
        }
        ponte.dirigir.side_effect = lambda e, d: pose.__setitem__(0, pose[0] + 4.0) if e > 0 else None
        controle = Controle(ponte, garra, ultrassons, cfg)

        # Simula aproximacao em varios quadros (crescendo/descendo na tela) ate sumir sob o deck.
        frames = iter([
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [295, 220, 345, 270]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.94, "bbox": [288, 240, 352, 304]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.95, "bbox": [280, 250, 360, 330]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
        ])

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            lambda **_: next(frames, {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}),
            lambda *_, **__: None,
        )
        cubo_ini = selecionar_cubo({
            "pronto": True,
            "largura": 640,
            "altura": 480,
            "deteccoes": [{"forma": "cubo", "confianca": 0.92, "bbox": [298, 210, 342, 254]}],
        })
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            capturou = missao._fase_alinhar_e_coletar(cubo_ini)
        self.assertTrue(capturou)
        garra.posicionar.assert_called_with("fechada")
        self.assertGreater(ponte.dirigir.call_count, 0)

    def test_descarta_piscada_curta_sem_entrar_em_coleta_nem_fechar_garra(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        ultrassons = Mock()
        ultrassons.atual.return_value = {"frente": Leitura(time.monotonic(), "ok", 14.0)}
        controle = Controle(ponte, garra, ultrassons, cfg)

        # Piscada de 2 quadros na parte inferior seguida por quadros vazios
        piscada = {
            "pronto": True,
            "largura": 640,
            "altura": 480,
            "deteccoes": [{"forma": "cubo", "confianca": 0.92, "bbox": [280, 260, 360, 340]}],
        }
        vazio = {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
        seq_confirm = iter([piscada, piscada, vazio, vazio, vazio, vazio])

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            lambda **_: next(seq_confirm, vazio),
            lambda *_, **__: None,
        )
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            confirmado = missao._confirmar_cubo_estavel(selecionar_cubo(piscada))
        self.assertIsNone(confirmado)

        # Se entrar em alinhamento e o falso positivo sumir sem passos de avanco, registra cooldown e nao fecha garra
        missao.ler_visao = lambda **_: vazio
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            capturou = missao._fase_alinhar_e_coletar(selecionar_cubo(piscada))
        self.assertFalse(capturou)
        self.assertEqual(len(missao.falsos_positivos), 1)
        garra.posicionar.assert_not_called()

    def test_descarta_deteccoes_saltando_na_tela_ou_geometria_invalida(self):
        # Porta fina/alta, caixa gigante no topo e parede branca acima do horizonte devem ser rejeitadas
        self.assertIsNone(selecionar_cubo({
            "pronto": True,
            "largura": 640,
            "altura": 480,
            "deteccoes": [{"forma": "cubo", "confianca": 0.95, "bbox": [290, 120, 330, 340]}],
        }))
        self.assertIsNone(selecionar_cubo({
            "pronto": True,
            "largura": 640,
            "altura": 480,
            "deteccoes": [{"forma": "cubo", "confianca": 0.95, "bbox": [200, 100, 320, 220]}],
        }))
        self.assertIsNone(selecionar_cubo({
            "pronto": True,
            "largura": 640,
            "altura": 480,
            "deteccoes": [{"forma": "cubo", "confianca": 0.95, "bbox": [427, 2, 634, 256]}],
        }))

        cfg = carregar(PADRAO)
        controle = Controle(Mock(), Mock(posicao="aberta", cfg=cfg["garra"]), Mock(atual=lambda: {}), cfg)
        frames = iter([
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [100, 260, 148, 308]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [480, 260, 528, 308]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [120, 260, 168, 308]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [460, 260, 508, 308]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [110, 260, 158, 308]}]},
            {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [{"forma": "cubo", "confianca": 0.93, "bbox": [490, 260, 538, 308]}]},
        ])
        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: (0.0, 0.0, 0.0),
            lambda s=1: nullcontext(),
            lambda **_: next(frames),
            lambda *_, **__: None,
        )
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            self.assertIsNone(missao._confirmar_cubo_estavel())

    def test_post_api_visao_atualiza_leitura_na_estacao(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.stop = threading.Event()
        estacao._visao = None
        estacao._visao_seq = 0
        estacao._visao_cond = threading.Condition()
        estacao._visao_ip = None

        with ThreadingHTTPServer(("127.0.0.1", 0), HandlerSilencioso) as servidor:
            servidor.estacao = estacao
            worker = threading.Thread(target=servidor.serve_forever, daemon=True)
            worker.start()
            try:
                cli = HTTPConnection(*servidor.server_address, timeout=2)
                payload = {
                    "pronto": True,
                    "largura": 640,
                    "altura": 480,
                    "conf": 0.9,
                    "deteccoes": [{"forma": "cubo", "confianca": 0.95, "bbox": [290, 220, 350, 280]}],
                }
                cli.request("POST", "/api/visao", json.dumps(payload), {"Content-Type": "application/json"})
                resp = cli.getresponse()
                resp.read()
                self.assertEqual(resp.status, 200)
                cli.close()
            finally:
                servidor.shutdown()
                worker.join()

        snap = estacao.ler_visao(espera_s=0.0)
        self.assertIsNotNone(snap)
        self.assertTrue(snap["pronto"])
        self.assertEqual(len(snap["deteccoes"]), 1)
        self.assertEqual(selecionar_cubo(snap)["confianca"], 0.95)

    def test_detecta_cubo_a_30cm_na_frente_logo_no_inicio_sem_sair_para_explorar(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        cubo_pos = (30.0, 0.0)
        segurando = [False]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        garra.posicionar.side_effect = lambda pos: (
            setattr(garra, "posicao", pos),
            segurando.__setitem__(0, pos == "fechada"),
        )

        def ler_frente():
            d = math.dist(pose[:2], cubo_pos)
            return Leitura(time.monotonic(), "ok", max(3.0, d) if not segurando[0] else 5.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 90.0),
            "direita": Leitura(time.monotonic(), "ok", 90.0),
        }
        giros_exploracao = [0]

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 6.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -5.0)
            elif esq < 0 < dir_:
                giros_exploracao[0] += 1
                pose[2] = (pose[2] + 15.0) % 360
            elif esq > 0 > dir_:
                giros_exploracao[0] += 1
                pose[2] = (pose[2] - 15.0) % 360

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        # Oscila 4 de 6 frames (perde 2 quadros) para validar confirmacao 3/6 logo na largada.
        chamada = [0]

        def ler_visao(**_kwargs):
            chamada[0] += 1
            if segurando[0]:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            if chamada[0] in (2, 4):
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            dist = max(6.0, math.dist(pose[:2], cubo_pos))
            tam = max(45.0, min(180.0, 2200.0 / dist))
            y2 = min(460.0, 250.0 + tam)
            return {
                "pronto": True,
                "largura": 640,
                "altura": 480,
                "deteccoes": [{"forma": "cubo", "confianca": 0.92, "bbox": [320 - tam / 2, y2 - tam, 320 + tam / 2, y2]}],
            }

        fases = []
        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            lambda m, *, fase=None, **__: fases.append(fase) if fase else None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
        )
        missao._fase_exploracao = Mock(side_effect=AssertionError("Nao deveria sair para explorar tendo o cubo a frente"))
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            res = missao.executar()

        self.assertEqual(res, "done")
        self.assertIn("align", fases)
        self.assertIn("coletando", fases)
        self.assertIn("return", fases)
        self.assertEqual(garra.posicionar.call_args_list, [call("fechada"), call("aberta")])

    def test_atualiza_mapa_limpando_obstaculo_antigo_e_segue_esquerda_livre(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        garra.posicionar.side_effect = lambda pos: setattr(garra, "posicao", pos)

        # Cenario exato da cozinha: frente=24, direita=29, esquerda=241 (ao virar para 90, frente vira > 200)
        def leituras():
            ang = pose[2] % 360
            agora = time.monotonic()
            if abs(erro_angular(90.0, ang)) < 25.0:
                return {
                    "frente": Leitura(agora, "ok", 220.0),
                    "esquerda": Leitura(agora, "ok", 80.0),
                    "direita": Leitura(agora, "ok", 24.0),
                }
            return {
                "frente": Leitura(agora, "ok", 24.0),
                "esquerda": Leitura(agora, "ok", 241.0),
                "direita": Leitura(agora, "ok", 29.0),
            }

        ultrassons = Mock()
        ultrassons.atual.side_effect = leituras
        avancou_em_rumo = []

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                avancou_em_rumo.append(pose[2])
                pose[:2] = deslocar(pose[:2], pose[2], 8.0)
                raise RuntimeError("Parou apos escapar para a esquerda")
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 30.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 30.0) % 360

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: leituras()["frente"])

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            lambda **_: {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            lambda *_, **__: None,
        )
        # Obstaculo antigo na memoria bloqueando a esquerda e celula atual ja explorada
        missao.mapa.ocupadas.add((0, 1))
        missao.mapa.ocupadas.add((0, 2))
        missao.mapa.exploradas.add((0, 0))

        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "escapar para a esquerda"):
                missao._fase_exploracao()

        self.assertNotIn((0, 1), missao.mapa.ocupadas)
        self.assertNotIn((0, 2), missao.mapa.ocupadas)
        self.assertTrue(any(abs(erro_angular(90.0, ang)) <= 10.0 for ang in avancou_em_rumo))

    def test_nao_fecha_garra_15cm_antes_quando_camera_ve_cubo_grande_mas_cubo_ainda_esta_a_20cm(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        cubo_pos = (35.0, 0.0)
        segurando = [False]
        dist_na_coleta = [None]
        dist_na_entrega = [None]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])

        def posicionar_garra(pos):
            garra.posicao = pos
            if pos == "fechada":
                segurando[0] = True
                dist_na_coleta[0] = math.dist(pose[:2], cubo_pos)
            elif pos == "aberta" and segurando[0]:
                segurando[0] = False
                dist_na_entrega[0] = math.dist(pose[:2], (0.0, 0.0))

        garra.posicionar.side_effect = posicionar_garra

        def ler_frente():
            d = math.dist(pose[:2], cubo_pos)
            return Leitura(time.monotonic(), "ok", max(2.5, d) if not segurando[0] else 5.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 90.0),
            "direita": Leitura(time.monotonic(), "ok", 90.0),
        }

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 3.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -3.0)
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 15.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 15.0) % 360

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        def ler_visao(**_kwargs):
            if segurando[0]:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            dist = math.dist(pose[:2], cubo_pos)
            # Cubo some no ponto cego abaixo do deck quando dist < 18 cm
            if dist < 18.0:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            # Quando dist <= 22 cm, y2_rel=0.76 e tam_rel=0.281: antes disparava coleta 20cm cedo!
            tam = 135.0 if dist <= 22.0 else max(48.0, min(130.0, 2200.0 / dist))
            y2 = 365.0 if dist <= 22.0 else min(360.0, 220.0 + tam)
            return {
                "pronto": True,
                "largura": 640,
                "altura": 480,
                "deteccoes": [{"forma": "cubo", "confianca": 0.94, "bbox": [320 - tam / 2, y2 - tam, 320 + tam / 2, y2]}],
            }

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            lambda *_, **__: None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
        )
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            res = missao.executar()

        self.assertEqual(res, "done")
        self.assertIsNotNone(dist_na_coleta[0])
        self.assertLessEqual(dist_na_coleta[0], 5.5)
        self.assertIsNotNone(dist_na_entrega[0])
        self.assertLessEqual(dist_na_entrega[0], 4.0)

    def test_exploracao_avanca_45cm_em_corredor_aberto_sem_girar_360_a_cada_15cm(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        cubo_pos = (75.0, 0.0)
        segurando = [False]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        garra.posicionar.side_effect = lambda pos: (
            setattr(garra, "posicao", pos),
            segurando.__setitem__(0, pos == "fechada"),
        )

        def ler_frente():
            ang = pose[2] % 360
            if not segurando[0] and abs(erro_angular(0.0, ang)) < 25.0:
                return Leitura(time.monotonic(), "ok", max(3.0, math.dist(pose[:2], cubo_pos)))
            if abs(erro_angular(180.0, ang)) < 25.0:
                return Leitura(time.monotonic(), "ok", max(10.0, pose[0] + 20.0))
            return Leitura(time.monotonic(), "ok", 22.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 22.0),
            "direita": Leitura(time.monotonic(), "ok", 22.0),
        }

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 6.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -5.0)
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 30.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 30.0) % 360

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        def ler_visao(**_kwargs):
            if segurando[0]:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            # Cubo so entra no alcance de visao depois que o AGV avancar >= 40 cm
            if pose[0] < 40.0 or abs(erro_angular(0.0, pose[2])) > 25.0:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []}
            dist = max(4.0, math.dist(pose[:2], cubo_pos))
            tam = max(40.0, min(140.0, 1800.0 / dist))
            y2 = min(370.0, 240.0 + tam)
            return {
                "pronto": True,
                "largura": 640,
                "altura": 480,
                "deteccoes": [{"forma": "cubo", "confianca": 0.94, "bbox": [320 - tam / 2, y2 - tam, 320 + tam / 2, y2]}],
            }

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            lambda *_, **__: None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
        )
        sondagens = []
        sondar_orig = missao._sondar_e_procurar

        def sondar_spy(cel):
            sondagens.append(cel)
            return sondar_orig(cel)

        missao._sondar_e_procurar = sondar_spy
        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            res = missao.executar()

        self.assertEqual(res, "done")
        self.assertLessEqual(len(sondagens), 2)
        self.assertEqual(garra.posicionar.call_args_list, [call("fechada"), call("aberta")])

    def test_fusao_ultrassom_frontal_corrige_patinagem_e_aprende_velocidade(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.80)
        pose = [0.0, 0.0, 0.0]
        frente_cm = [140.0]
        t_sim = [10.0]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": Leitura(t_sim[0], "ok", frente_cm[0]),
            "esquerda": Leitura(t_sim[0], "ok", 90.0),
            "direita": Leitura(t_sim[0], "ok", 90.0),
        }

        # Simula patinagem severa: odometria anda so 2.5 cm/iteracao enquanto US-F cai 6.0 cm/iteracao (48 cm reais!)
        def dirigir(esq, dir_):
            t_sim[0] += 0.15
            if esq > 0 and dir_ > 0:
                pose[0] += 2.5
                frente_cm[0] -= 6.0

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        correcoes = []
        vels_aprendidas = []

        def corrigir_pose(dx, dy):
            correcoes.append((dx, dy))
            pose[0] += dx
            pose[1] += dy

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            lambda **_: {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            lambda *_, **__: None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
            corrigir_pose=corrigir_pose,
            atualizar_vel_nominal=lambda v: vels_aprendidas.append(v),
        )
        with patch("agilv_pi.navegacao.missao_autonoma.time.monotonic", side_effect=lambda: t_sim[0]), \
             patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            missao.avancar_reto(45.0, parar_frente_cm=20.0, prazo_s=6.0)

        self.assertGreater(len(correcoes), 0)
        self.assertGreater(len(vels_aprendidas), 0)
        # Distancia real percorrida no US-F = 140 - frente_cm; fusao 0.85 corrige 85% do erro de patinagem (45 -> 98.55 vs 108 cm)
        desloc_real = 140.0 - frente_cm[0]
        self.assertGreater(pose[0], 95.0)
        self.assertAlmostEqual(pose[0], desloc_real, delta=10.0)

    def test_limite_sondagens_nao_para_apos_quatro_varreduras_360(self):
        cfg = carregar(PADRAO)
        controle = Controle(Mock(), Mock(posicao="aberta", cfg=cfg["garra"]), Mock(), cfg)
        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: (0.0, 0.0, 0.0),
            lambda s=1: nullcontext(),
            lambda **_: {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            lambda *_, **__: None,
        )
        for i in range(4):
            missao.mapa.marcar_sondada((i * 4, 0))
        self.assertGreater(len(missao.mapa.exploradas), 64)
        self.assertEqual(missao.sondagens_realizadas, 0)

    def test_bloqueia_projecao_de_paredes_durante_giro_rapido(self):
        cfg = carregar(PADRAO)
        ultrassons = Mock()
        ultrassons.atual.return_value = {
            "frente": Leitura(time.monotonic(), "ok", 40.0),
            "esquerda": Leitura(time.monotonic(), "ok", 40.0),
        }
        controle = Controle(Mock(), Mock(posicao="aberta", cfg=cfg["garra"]), ultrassons, cfg)
        gyro_val = [25.0]
        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: (0.0, 0.0, 0.0),
            lambda s=1: nullcontext(),
            lambda **_: {"pronto": True, "largura": 640, "altura": 480, "deteccoes": []},
            lambda *_, **__: None,
            ler_gyro=lambda: gyro_val[0],
        )
        missao._atualizar_mapa_sensores()
        self.assertEqual(len(missao.mapa.ocupadas), 0)

        gyro_val[0] = 2.0
        missao._atualizar_mapa_sensores()
        self.assertGreater(len(missao.mapa.ocupadas), 0)

    def test_piscada_falsa_em_movimento_faz_checadinha_sem_avancar_descarta_e_retoma_rota(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])

        def ler_frente():
            ang = pose[2] % 360
            if abs(erro_angular(0.0, ang)) < 25.0:
                return Leitura(time.monotonic(), "ok", max(15.0, 95.0 - pose[0]))
            if abs(erro_angular(180.0, ang)) < 25.0:
                return Leitura(time.monotonic(), "ok", max(15.0, pose[0] + 15.0))
            return Leitura(time.monotonic(), "ok", 22.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 22.0),
            "direita": Leitura(time.monotonic(), "ok", 22.0),
        }
        rumos_vistos = []

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 6.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -5.0)
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 5.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 5.0) % 360
            rumos_vistos.append(pose[2])

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        emitiu_piscada = [False]

        def ler_visao(**_kwargs):
            # Emite 1 piscada falsa para a direita (~36%) ao passar por x >= 10 cm andando para 0 deg
            if not emitiu_piscada[0] and pose[0] >= 10.0 and abs(erro_angular(0.0, pose[2])) <= 6.0:
                emitiu_piscada[0] = True
                return {
                    "pronto": True,
                    "largura": 640,
                    "altura": 480,
                    "deteccoes": [],
                    "pistas": [{"forma": "cubo", "confianca": 0.36, "erro_horizontal": 0.50, "bbox": [450, 210, 480, 240]}],
                }
            # Ao virar para checar (~-14 deg), modelo nao detecta mais nada
            return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [], "pistas": []}

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            lambda *_, **__: None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
        )
        missao.mapa.marcar_sondada((0, 0))
        missao.mapa.livres.update({(1, 0), (2, 0), (3, 0)})

        pos_apos_checadinha = []
        inv_orig = missao._investigar_pista

        def inv_spy(*args, **kwargs):
            res_inv = inv_orig(*args, **kwargs)
            pos_apos_checadinha.append((tuple(pose), res_inv))
            return res_inv

        pos_na_meta = []
        sondar_orig = missao._sondar_e_procurar

        def sondar_spy(cel):
            if cel == (3, 0) or pose[0] >= 35.0:
                pos_na_meta.append(tuple(pose))
                raise RuntimeError("Chegou ao fim da rota original")
            return sondar_orig(cel)

        missao._investigar_pista = inv_spy
        missao._sondar_e_procurar = sondar_spy

        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "Chegou ao fim da rota original"):
                missao._fase_exploracao()

        self.assertTrue(emitiu_piscada[0])
        self.assertEqual(len(pos_apos_checadinha), 1)
        self.assertIsNone(pos_apos_checadinha[0][1])
        # Durante a checadinha nao saiu andando em direcao a piscada (y mantido perto de 0)
        self.assertLess(abs(pos_apos_checadinha[0][0][1]), 3.5)
        self.assertTrue(any(abs(erro_angular(346.0, ang)) <= 6.0 for ang in rumos_vistos))
        self.assertGreaterEqual(pos_na_meta[0][0], 35.0)
        self.assertLess(abs(pos_na_meta[0][1]), 3.5)
        self.assertEqual(len(missao.falsos_positivos), 1)
        garra.posicionar.assert_not_called()

    def test_piscada_real_a_1m_continua_detectando_na_checadinha_aproxima_e_coleta(self):
        cfg = carregar(PADRAO)
        cfg["movimento"].update(potencia=1.0, folga_frente_cm=25)
        cfg["coleta"].update(potencia=0.85)
        pose = [0.0, 0.0, 0.0]
        cubo_pos = (80.0, -28.0)
        segurando = [False]
        ponte = Mock()
        garra = Mock(posicao="aberta", cfg=cfg["garra"])
        garra.posicionar.side_effect = lambda pos: (
            setattr(garra, "posicao", pos),
            segurando.__setitem__(0, pos == "fechada"),
        )

        def ler_frente():
            dx = cubo_pos[0] - pose[0]
            dy = cubo_pos[1] - pose[1]
            d_cubo = math.hypot(dx, dy)
            ang_cubo = math.degrees(math.atan2(dy, dx))
            if not segurando[0] and abs(erro_angular(pose[2], ang_cubo)) < 18.0:
                return Leitura(time.monotonic(), "ok", max(3.0, d_cubo))
            return Leitura(time.monotonic(), "ok", 160.0)

        ultrassons = Mock()
        ultrassons.atual.side_effect = lambda: {
            "frente": ler_frente(),
            "esquerda": Leitura(time.monotonic(), "ok", 90.0),
            "direita": Leitura(time.monotonic(), "ok", 90.0),
        }

        def dirigir(esq, dir_):
            if esq > 0 and dir_ > 0:
                pose[:2] = deslocar(pose[:2], pose[2], 6.0)
            elif esq < 0 and dir_ < 0:
                pose[:2] = deslocar(pose[:2], pose[2], -5.0)
            elif esq < 0 < dir_:
                pose[2] = (pose[2] + 6.0) % 360
            elif esq > 0 > dir_:
                pose[2] = (pose[2] - 6.0) % 360

        ponte.dirigir.side_effect = dirigir
        controle = Controle(ponte, garra, ultrassons, cfg)
        controle._frente_nova = Mock(side_effect=lambda *_: ler_frente())

        emitiu_piscada_mov = [False]

        def ler_visao(**_kwargs):
            if segurando[0]:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [], "pistas": []}
            dx = cubo_pos[0] - pose[0]
            dy = cubo_pos[1] - pose[1]
            dist = math.hypot(dx, dy)
            ang_cubo = math.degrees(math.atan2(dy, dx))
            diff = erro_angular(pose[2], ang_cubo)
            # Andando reto a ~85 cm: emite 1 piscada de 38% indicando erro para a direita (~0.55)
            if not emitiu_piscada_mov[0] and pose[0] >= 8.0 and abs(erro_angular(0.0, pose[2])) <= 6.0:
                emitiu_piscada_mov[0] = True
                return {
                    "pronto": True,
                    "largura": 640,
                    "altura": 480,
                    "deteccoes": [],
                    "pistas": [{"forma": "cubo", "confianca": 0.38, "erro_horizontal": 0.55, "bbox": [460, 210, 492, 242]}],
                }
            if abs(diff) > 22.0 or dist > 105.0:
                return {"pronto": True, "largura": 640, "altura": 480, "deteccoes": [], "pistas": []}
            erro_h = max(-0.95, min(0.95, diff / 28.0))
            cx = 320.0 + erro_h * 320.0
            tam = max(24.0, min(140.0, 2200.0 / max(dist, 8.0)))
            y2 = min(370.0, 220.0 + tam)
            bbox = [cx - tam / 2, y2 - tam, cx + tam / 2, y2]
            if dist <= 65.0:
                return {
                    "pronto": True,
                    "largura": 640,
                    "altura": 480,
                    "deteccoes": [{"forma": "cubo", "confianca": 0.78, "bbox": bbox}],
                    "pistas": [],
                }
            # Entre 65 e 105 cm: continua enxergando ~42% ao dar a checadinha
            return {
                "pronto": True,
                "largura": 640,
                "altura": 480,
                "deteccoes": [],
                "pistas": [{"forma": "cubo", "confianca": 0.42, "erro_horizontal": erro_h, "bbox": bbox}],
            }

        missao = MissaoAutonoma(
            controle,
            10.5,
            lambda: tuple(pose),
            lambda s=1: nullcontext(),
            ler_visao,
            lambda *_, **__: None,
            corrigir_reta=correcao_reta,
            imu_estabilizado=lambda: True,
            escala=7.5,
        )
        missao.mapa.marcar_sondada((0, 0))
        missao.mapa.livres.update({(1, 0), (2, 0), (3, 0)})

        with patch("agilv_pi.navegacao.missao_autonoma.time.sleep"):
            res = missao.executar()

        self.assertEqual(res, "done")
        self.assertEqual(garra.posicionar.call_args_list, [call("fechada"), call("aberta")])


if __name__ == "__main__":
    unittest.main()
