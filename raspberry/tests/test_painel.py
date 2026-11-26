import json
import threading
import unittest
from collections import deque
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch

from agilv_pi import painel
from agilv_pi.estacao import Estacao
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


if __name__ == "__main__":
    unittest.main()
