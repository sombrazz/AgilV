"""Serve camera frames with best.pt detections for the AgilV dashboard."""
import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import cv2

from camera_source import LatestCamera
from detector import TRAINED_MODEL, annotate_image, infer, load_trained_model


def encode_jpeg(image):
    ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise RuntimeError("Nao foi possivel codificar a imagem.")
    return jpeg.tobytes()


class Saida:
    """Latest annotated frame and its detections, safe for concurrent readers."""

    def __init__(self, modelo):
        self.condition = threading.Condition()
        self.jpeg = None
        self.sequence = 0
        self.estado = {
            "pronto": False,
            "erro": None,
            "modelo": Path(modelo).name,
            "timestamp": 0.0,
            "idade_s": None,
            "largura": 0,
            "altura": 0,
            "fps_camera": 0.0,
            "fps_deteccao": 0.0,
            "deteccoes": [],
        }

    def publicar(self, jpeg, timestamp, deteccoes, largura, altura, fps_camera, fps_deteccao):
        with self.condition:
            self.jpeg = jpeg
            self.sequence += 1
            self.estado.update(
                pronto=True,
                erro=None,
                timestamp=timestamp,
                largura=largura,
                altura=altura,
                fps_camera=round(fps_camera, 1),
                fps_deteccao=round(fps_deteccao, 1),
                deteccoes=deteccoes,
            )
            self.condition.notify_all()

    def falhar(self, mensagem):
        with self.condition:
            self.estado.update(pronto=False, erro=mensagem)
            self.condition.notify_all()

    def instantaneo(self):
        with self.condition:
            estado = dict(self.estado)
            idade = time.time() - estado["timestamp"] if estado["timestamp"] else None
            estado["idade_s"] = None if idade is None else round(idade, 2)
            return self.jpeg, self.sequence, estado


class Servico:
    def __init__(self, fonte, modelo, conf, imgsz, saida):
        self.fonte, self.modelo, self.conf, self.imgsz = fonte, modelo, conf, imgsz
        self.saida = saida
        self.parar = threading.Event()
        self.camera = None
        self.worker = None

    def iniciar(self):
        self.camera = LatestCamera(self.fonte).start()
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def _run(self):
        camera = self.camera
        try:
            limite = time.monotonic() + 20
            while not self.parar.is_set():
                frame, _, _, _, erro = camera.snapshot()
                if erro:
                    raise RuntimeError(erro)
                if frame is not None:
                    break
                if time.monotonic() >= limite:
                    raise RuntimeError("A camera nao entregou imagens em 20 segundos.")
                self.parar.wait(0.02)
            if self.parar.is_set():
                return
            import torch

            device = "0" if torch.cuda.is_available() else "cpu"
            model = load_trained_model(self.modelo)
            args = SimpleNamespace(backend="treinado", conf=self.conf, imgsz=self.imgsz)
            ultima = -1
            while not self.parar.is_set():
                frame, timestamp, sequencia, fps_camera, erro = camera.snapshot()
                if erro:
                    raise RuntimeError(erro)
                if frame is None or sequencia == ultima:
                    self.parar.wait(0.01)
                    continue
                ultima = sequencia
                deteccoes, _, fps = infer(model, frame, timestamp, args, device)
                jpeg = encode_jpeg(annotate_image(frame, deteccoes))
                altura, largura = frame.shape[:2]
                self.saida.publicar(jpeg, timestamp, deteccoes, largura, altura,
                                    fps_camera, fps)
        except Exception as exc:
            self.saida.falhar(str(exc))
        finally:
            camera.close()
            self.camera = None

    def fechar(self):
        self.parar.set()
        if self.worker is not None:
            self.worker.join(timeout=10)


def handler_for(saida):
    class Handler(BaseHTTPRequestHandler):
        def cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")

        def json(self, status, obj):
            body = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.cors()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def html(self, body):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.cors()
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            rota = self.path.split("?", 1)[0]
            if rota == "/saude":
                _, _, estado = saida.instantaneo()
                status = 200 if estado["pronto"] and not estado["erro"] else 503
                return self.json(status, estado)
            if rota == "/deteccoes":
                _, _, estado = saida.instantaneo()
                return self.json(200, estado)
            if rota == "/stream.mjpg":
                return self.stream()
            if rota == "/":
                pagina = (
                    "<!doctype html><meta charset=utf-8>"
                    "<title>AGV - visao</title>"
                    "<body style='margin:0;background:#111;color:#ddd;font:14px monospace'>"
                    "<h2 style='padding:12px'>AGV - camera + best.pt</h2>"
                    "<img src='/stream.mjpg' style='width:100%;max-width:960px'>"
                    "<pre id='d' style='padding:12px'>conectando...</pre>"
                    "<script>setInterval(async()=>{try{d.textContent=JSON.stringify("
                    "await (await fetch('/deteccoes')).json(),null,2)}catch(e){"
                    "d.textContent=String(e)}},1000)</script>"
                ).encode("utf-8")
                return self.html(pagina)
            self.send_error(404)

        def stream(self):
            self.send_response(200)
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.cors()
            self.end_headers()
            sequencia = -1
            try:
                while True:
                    with saida.condition:
                        pronto = saida.condition.wait_for(
                            lambda: saida.jpeg is not None and saida.sequence != sequencia,
                            timeout=10,
                        )
                        if not pronto:
                            return
                        frame, sequencia = saida.jpeg, saida.sequence
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

        def log_message(self, *args):
            pass

    return Handler


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fonte", default="http://raspberrypi.local:8000/stream.mjpg",
                     help="URL MJPEG/RTSP do Raspberry ou indice da camera USB")
    cli.add_argument("--usb", type=int, help="Abre uma camera USB local em vez da URL")
    cli.add_argument("--modelo", type=Path, default=TRAINED_MODEL)
    cli.add_argument("--conf", type=float, default=0.35)
    cli.add_argument("--imgsz", type=int, default=640)
    cli.add_argument("--bind", default="127.0.0.1")
    cli.add_argument("--porta", type=int, default=8090)
    args = cli.parse_args()
    if not 0 < args.conf <= 1:
        cli.error("--conf deve estar entre 0 e 1.")
    if args.imgsz < 32:
        cli.error("--imgsz deve ser pelo menos 32.")
    if not 1 <= args.porta <= 65535:
        cli.error("--porta invalida.")
    fonte = args.usb if args.usb is not None else args.fonte
    if isinstance(fonte, str) and not fonte.startswith(("http://", "https://", "rtsp://")):
        cli.error("Informe uma URL http(s)/rtsp ou use --usb.")
    if not args.modelo.is_file():
        cli.error(f"Pesos nao encontrados: {args.modelo}")

    saida = Saida(args.modelo)
    servico = Servico(fonte, args.modelo, args.conf, args.imgsz, saida)
    servidor = ThreadingHTTPServer((args.bind, args.porta), handler_for(saida))
    servidor.daemon_threads = True
    try:
        servico.iniciar()
        print(f"Visao em http://{args.bind}:{servidor.server_port}/stream.mjpg", flush=True)
        print(f"Deteccoes em http://{args.bind}:{servidor.server_port}/deteccoes", flush=True)
        print(f"Fonte: {fonte} | Modelo: {args.modelo}", flush=True)
        servidor.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
        servico.fechar()


if __name__ == "__main__":
    main()
