import json
import threading
import time
import unittest
from collections import deque
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch

import agilv_pi.estacao as estacao_mod
from agilv_pi import painel
from agilv_pi.estacao import Estacao
from agilv_pi.navegacao.odometria import Odometria
from agilv_pi.painel import Handler


class HandlerSilencioso(Handler):
    def log_message(self, *_):
        pass


class PainelTest(unittest.TestCase):
    def test_inicio_da_camera_independe_da_inicializacao_do_gpio(self):
        casos = (
            (["--hardware"], []),
            (["--hardware", "--camera-usb", "0"], ["--usb", "0"]),
            (["--camera"], []),
            (["--hardware", "--sem-camera"], None),
            ([], None),
        )
        for opcoes, argumentos_camera in casos:
            with (
                self.subTest(opcoes=opcoes),
                patch.object(painel, "ThreadingHTTPServer") as servidor,
                patch.object(painel, "carregar"),
                patch.object(painel, "Estacao", side_effect=ValueError("Pinagem incompleta")),
                patch.object(painel.importlib.util, "find_spec", return_value=object()),
                patch.object(painel.subprocess, "Popen") as abrir_camera,
                patch.object(painel, "encerrar_camera") as fechar_camera,
                patch("builtins.print"),
            ):
                servidor.return_value.serve_forever.side_effect = KeyboardInterrupt
                painel.main(["--api-only", *opcoes])

                servidor.return_value.serve_forever.assert_called_once_with()
                if argumentos_camera is None:
                    abrir_camera.assert_not_called()
                    fechar_camera.assert_not_called()
                else:
                    abrir_camera.assert_called_once_with(
                        [painel.sys.executable, str(painel.RAIZ / "visao" / "iniciar_camera.py"), *argumentos_camera],
                        start_new_session=painel.os.name == "posix",
                    )
                    fechar_camera.assert_called_once_with(abrir_camera.return_value)

    def test_estado_expoe_pwm_com_sinal_e_nominal_em_porcentagem(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.falha = None
        estacao.dados = {"ticks": 12}
        estacao.controle = Mock()
        estacao.controle.ponte.ultimas = {"esquerda": -.25, "direita": .35}
        estacao.controle.mov = {"potencia": .35}
        estacao.controle.garra.posicao = "aberta"
        estacao.modo, estacao.acao, estacao.aviso = "manual", "a", ""
        estacao.livre, estacao.ocupado, estacao.trilha = set(), set(), []
        estacao.escala = None
        estacao.estado_tabuleiro = Mock(return_value={})
        estacao.pronto_exploracao, estacao.fase_exploracao = False, "idle"
        self.assertEqual(estacao.estado()["power"], {
            "esquerda": -25, "direita": 35, "nominal": 35,
        })

    def test_post_repassa_um_comando_sem_chave(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), HandlerSilencioso) as servidor:
            servidor.estacao = Mock()
            worker = threading.Thread(target=servidor.serve_forever)
            worker.start()
            try:
                cliente = HTTPConnection(*servidor.server_address, timeout=2)
                cliente.request("POST", "/api/comando", json.dumps({"command": "w"}),
                                {"Origin": "http://localhost:3000", "Content-Type": "application/json"})
                resposta = cliente.getresponse()
                dados = json.loads(resposta.read())
                self.assertEqual(resposta.status, 200)
                self.assertEqual(dados, {"ok": True})
                self.assertEqual(resposta.getheader("Access-Control-Allow-Origin"), "*")
                cliente.close()
                servidor.estacao.comando.assert_called_once_with("w")
            finally:
                servidor.shutdown()
                worker.join()

    def test_saude_e_preflight_cors(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), HandlerSilencioso) as servidor:
            servidor.estacao = Mock()
            worker = threading.Thread(target=servidor.serve_forever)
            worker.start()
            try:
                cliente = HTTPConnection(*servidor.server_address, timeout=2)
                cliente.request("GET", "/api/saude")
                resposta = cliente.getresponse()
                dados = json.loads(resposta.read())
                self.assertEqual(resposta.status, 200)
                self.assertTrue(dados["hardware"])
                self.assertEqual(resposta.getheader("Access-Control-Allow-Origin"), "*")
                cliente.close()

                cliente = HTTPConnection(*servidor.server_address, timeout=2)
                cliente.request("OPTIONS", "/api/comando", headers={
                    "Origin": "http://localhost:3000",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "content-type",
                })
                resposta = cliente.getresponse()
                resposta.read()
                self.assertEqual(resposta.status, 204)
                self.assertEqual(resposta.getheader("Access-Control-Allow-Headers"), "Content-Type")
                self.assertIn("POST", resposta.getheader("Access-Control-Allow-Methods"))
                cliente.close()
            finally:
                servidor.shutdown()
                worker.join()

    def test_estado_e_comando_avisam_sem_hardware(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), HandlerSilencioso) as servidor:
            servidor.estacao = None
            worker = threading.Thread(target=servidor.serve_forever)
            worker.start()
            try:
                cliente = HTTPConnection(*servidor.server_address, timeout=2)
                cliente.request("GET", "/api/estado")
                resposta = cliente.getresponse()
                dados = json.loads(resposta.read())
                self.assertEqual(resposta.status, 503)
                self.assertIn("GPIO", dados["error"])
                self.assertEqual(resposta.getheader("Access-Control-Allow-Origin"), "*")
                cliente.close()

                cliente = HTTPConnection(*servidor.server_address, timeout=2)
                cliente.request("POST", "/api/comando", json.dumps({"command": "w"}),
                                {"Content-Type": "application/json"})
                resposta = cliente.getresponse()
                dados = json.loads(resposta.read())
                self.assertEqual(resposta.status, 503)
                self.assertIn("GPIO", dados["error"])
                cliente.close()
            finally:
                servidor.shutdown()
                worker.join()

    def test_mapa_descarta_eco_antigo_e_frente_com_garra_fechada(self):
        estacao = Estacao.__new__(Estacao)
        estacao.pose = [0, 0, 0]
        estacao.trilha = deque([(0, 0)])
        estacao.livre, estacao.ocupado = set(), set()
        estacao.controle = Mock()
        estacao.controle.garra.posicao = "fechada"
        us = {lado: {"estado": "ok", "cm": 45, "idade_s": .1}
              for lado in ("frente", "esquerda", "direita")}
        us["direita"]["idade_s"] = 4
        estacao.atualizar_mapa(us)
        self.assertEqual(estacao.ocupado, {(0, 3)})
        self.assertIn((0, 1), estacao.livre)

    def test_parada_aceita_durante_coleta(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.acao = "pegar"
        estacao.stop = threading.Event()
        estacao.comando("stop")
        self.assertTrue(estacao.stop.is_set())

    def test_mapa_marca_obstaculos_no_fim_dos_ecos(self):
        estacao = Estacao.__new__(Estacao)
        estacao.pose = [0., 0., 0.]
        estacao.trilha = deque([(0, 0)])
        estacao.livre, estacao.ocupado = set(), set()
        estacao.controle = Mock()
        estacao.controle.garra.posicao = "aberta"
        us = {lado: {"estado": "ok", "idade_s": .1, "cm": 16.}
              for lado in ("frente", "esquerda", "direita")}
        estacao.atualizar_mapa(us)
        self.assertEqual(estacao.ocupado, {(0, 1), (0, -1), (1, 0)})
        self.assertFalse(estacao.livre & estacao.ocupado)
        self.assertNotIn((0, 0), estacao.livre)

    def test_soltar_abre_garra_como_o_botao_do_painel(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.acao = "soltar"
        estacao.controle = Mock()
        estacao.executar("soltar")
        estacao.controle.garra.posicionar.assert_called_once_with("aberta")
        self.assertIsNone(estacao.acao)

    def test_manual_envia_passo_sem_protecao(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.controle = Mock()
        estacao.aviso = ""
        estacao.modo = "manual"
        estacao.executar("w")
        estacao.controle.manual.assert_called_once_with("w", protegido=False)

    def test_segurar_mantem_motor_e_para_imediatamente_no_stop(self):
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
        estacao.controle = Mock()

        estacao.comando("segurar w")
        self.assertEqual(estacao.acao, "w")
        self.assertFalse(estacao.referenciado)
        estacao.controle.dirigir_livre.assert_called_with("w")

        estacao.comando("segurar w")
        estacao.comando("segurar d")
        self.assertEqual(estacao.acao, "d")
        estacao.controle.dirigir_livre.assert_called_with("d")

        estacao.comando("stop")
        self.assertIsNone(estacao.acao)
        self.assertFalse(estacao.segurando)
        estacao.controle.ponte.parar.assert_called_once()
        if estacao.worker:
            estacao.worker.join(timeout=1)

    def test_segurar_para_por_timeout_sem_renovacao(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.stop = threading.Event()
        estacao.fim = threading.Event()
        estacao.falha = None
        estacao.acao = None
        estacao.aviso = ""
        estacao.modo = "manual"
        estacao.referenciado = False
        estacao.worker = None
        estacao.segurando = False
        estacao.segurar_ate = 0.0
        estacao.segurar_seq = 0
        estacao.controle = Mock()

        with patch.object(estacao_mod, "SEGURAR_TIMEOUT_S", 0.06):
            estacao.comando("segurar w")
            estacao.worker.join(timeout=1)

        self.assertFalse(estacao.worker.is_alive())
        self.assertIsNone(estacao.acao)
        self.assertFalse(estacao.segurando)
        estacao.controle.ponte.parar.assert_called_once()

    def test_estado_expoe_distancia_e_reiniciar_mapa_zera_odometro(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.falha = None
        estacao.dados = {"ticks": 28, "pose": [30.0, 0.0, 0.0]}
        estacao.controle = Mock()
        estacao.controle.ponte.ultimas = {"esquerda": 0.0, "direita": 0.0}
        estacao.controle.mov = {"potencia": 0.35}
        estacao.controle.garra.posicao = "aberta"
        estacao.modo, estacao.acao, estacao.aviso = "manual", None, ""
        estacao.livre, estacao.ocupado, estacao.trilha = set(), set(), deque([(0, 0)])
        estacao.escala = 7.5
        estacao.distancia_cm = 30.48
        estacao.ticks_inicio_mapa = 20
        estacao.cubo_missao = None
        estacao._visao = None
        estacao.estado_tabuleiro = Mock(return_value={})
        estacao.pronto_exploracao, estacao.fase_exploracao = True, "idle"

        estado = estacao.estado()
        self.assertEqual(estado["distance_cm"], 30.5)
        self.assertEqual(estado["odometer_ticks"], 8)
        self.assertEqual(estado["cm_por_pulso"], 7.5)
        self.assertEqual(estado["encoder_cal"]["etapa"], "inativa")
        self.assertEqual(estado["encoder_cal"]["cm_por_pulso"], 7.5)

        estacao.encoder = Mock()
        estacao.encoder.contar.return_value = 42
        estacao.odom = Odometria(7.5, 1, 0.0)
        estacao.pose = estacao.odom.pose
        estacao.reiniciar_mapa(0, 0, 0)
        self.assertEqual(estacao.distancia_cm, 0.0)
        self.assertEqual(estacao.ticks_inicio_mapa, 42)
        self.assertEqual(estacao.estado()["distance_cm"], 0.0)
        self.assertEqual(estacao.estado()["odometer_ticks"], 0)

        estacao.escala = None
        self.assertIsNone(estacao.estado()["distance_cm"])

    def test_manual_nao_usa_dead_reckoning_enquanto_explorar_usa(self):
        def rodar_um_ciclo(acao):
            estacao = Estacao.__new__(Estacao)
            estacao.lock = threading.RLock()
            estacao.fim = threading.Event()
            estacao.stop = threading.Event()
            estacao.falha = None
            estacao.modo = "manual" if acao == "w" else "missao"
            estacao.acao = acao
            estacao.marcha_missao = 1
            estacao.escala = 7.5
            estacao.eixo_giro = 2
            estacao.bias_giro = [0.0, 0.0, 0.0]
            estacao.bias_acel = [0.0, 0.0, 0.0]
            estacao.odom = Odometria(7.5, 1, 0.0)
            estacao.odom.referenciar(0.0, 0.0, 0.0, 10.0, 5)
            estacao.pose = estacao.odom.pose
            estacao.distancia_cm = 0.0
            estacao._ultimo_amostra_t = 10.4
            estacao._ultimo_tick_valor = 5
            estacao._ultimo_tick_mov_t = 10.0
            estacao.calibrador = None
            estacao.segurando = False
            estacao.estabilizar_reto = False
            estacao.livre, estacao.ocupado = set(), set()
            estacao.trilha = deque([(0, 0)])
            estacao.controle = Mock()
            estacao.controle.ponte.ultimas = {"esquerda": 0.5, "direita": 0.5}
            estacao.controle.garra.posicao = "aberta"
            estacao.imu = Mock()
            estacao.imu.ler.return_value = {"acel_g": [0.0, 0.0, 1.0], "giro_graus_s": [0.0, 0.0, 0.0]}
            estacao.us = Mock()
            estacao.encoder = Mock()
            estacao.encoder.contar.return_value = 5

            def parar_depois(_):
                estacao.fim.set()

            estacao.fim.wait = parar_depois
            with patch.object(estacao_mod, "distancias", return_value={
                lado: {"estado": "fora de alcance", "cm": None, "idade_s": 0.0}
                for lado in ("frente", "esquerda", "direita")
            }), patch.object(time, "monotonic", return_value=10.5):
                estacao.amostrar()
            self.assertIsNone(estacao.falha)
            return estacao.pose[0], estacao.distancia_cm

        x_manual, dist_manual = rodar_um_ciclo("w")
        x_explorar, dist_explorar = rodar_um_ciclo("explorar")
        self.assertEqual(x_manual, 0.0)
        self.assertEqual(dist_manual, 0.0)
        self.assertGreater(x_explorar, 0.5)
        self.assertAlmostEqual(dist_explorar, x_explorar, places=5)

    def test_zupt_corrige_deriva_do_giroscopio_parado_e_ignora_rotacao_manual(self):
        estacao = Estacao.__new__(Estacao)
        estacao.lock = threading.RLock()
        estacao.fim = threading.Event()
        estacao.stop = threading.Event()
        estacao.falha = None
        estacao.modo = "manual"
        estacao.acao = None
        estacao.marcha_missao = 0
        estacao.escala = 7.5
        estacao.eixo_giro = 2
        estacao.bias_giro = [0.0, 0.0, 0.0]
        estacao.bias_acel = [0.0, 0.0, 0.0]
        estacao.odom = Odometria(7.5, 1, 0.0)
        estacao.odom.referenciar(0.0, 0.0, 0.0, 10.0, 0)
        estacao.pose = estacao.odom.pose
        estacao.distancia_cm = 0.0
        estacao._ultimo_amostra_t = 10.0
        estacao._ultimo_tick_valor = 0
        estacao._ultimo_tick_mov_t = 10.0
        estacao._motores_parados_desde = None
        estacao.calibrador = None
        estacao.segurando = False
        estacao.estabilizar_reto = False
        estacao.livre, estacao.ocupado = set(), set()
        estacao.trilha = deque([(0, 0)])
        estacao.controle = Mock()
        estacao.controle.ponte.ultimas = {"esquerda": 0.0, "direita": 0.0}
        estacao.controle.garra.posicao = "aberta"
        estacao.imu = Mock()
        estacao.us = Mock()
        estacao.encoder = Mock()
        estacao.encoder.contar.return_value = 0

        # Deriva de +1.2 deg/s com motores parados por > 0.45s deve puxar bias na direcao de 1.2
        giro_atual = [1.2]
        estacao.imu.ler.side_effect = lambda: {"acel_g": [0.0, 0.0, 1.0], "giro_graus_s": [0.0, 0.0, giro_atual[0]]}

        # Simula 25 ciclos parados usando relogio controlado
        t_seq = [10.0 + i * 0.06 for i in range(1, 26)]
        idx = [0]

        def mono():
            return t_seq[min(idx[0], len(t_seq) - 1)]

        def wait_tick(_):
            idx[0] += 1
            if idx[0] >= len(t_seq):
                estacao.fim.set()

        estacao.fim.wait = wait_tick
        with patch.object(estacao_mod, "distancias", return_value={
            lado: {"estado": "fora de alcance", "cm": None, "idade_s": 0.0}
            for lado in ("frente", "esquerda", "direita")
        }), patch.object(time, "monotonic", side_effect=mono):
            estacao.amostrar()

        self.assertIsNone(estacao.falha)
        self.assertGreater(estacao.odom.bias, 0.5)
        bias_pos_zupt = estacao.odom.bias

        # Rotacao rapida manual (> 3.5 deg/s) nao deve alterar o bias aprendido
        estacao.fim.clear()
        idx[0] = 0
        t_seq[:] = [12.0 + i * 0.06 for i in range(1, 12)]
        giro_atual[0] = 25.0
        with patch.object(estacao_mod, "distancias", return_value={
            lado: {"estado": "fora de alcance", "cm": None, "idade_s": 0.0}
            for lado in ("frente", "esquerda", "direita")
        }), patch.object(time, "monotonic", side_effect=mono):
            estacao.amostrar()
        self.assertAlmostEqual(estacao.odom.bias, bias_pos_zupt, places=5)


if __name__ == "__main__":
    unittest.main()
