"""Serve camera frames with best.pt detections for the AgilV dashboard."""
import argparse
import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlparse

import cv2
import numpy as np

from camera_source import LatestCamera
from detector import TRAINED_MODEL, annotate_image, infer, load_trained_model


LIMIAR_PISTA_MIN = 0.28


def cubo_colorido_no_piso(frame, item, limiar, *, exigir_cor_forte=False):
    """Aceita apenas cubos coloridos coerentes com o horizonte, escala no piso e cor HSV."""
    forma = str(item.get("forma", "")).lower()
    orig = str(item.get("classe_original", "")).lower()
    if forma not in ("cubo", "cube") and orig not in ("cubo", "cube"):
        return False
    if float(item.get("confianca", 0.0)) <= limiar:
        return False

    h, w = frame.shape[:2]
    if h <= 0 or w <= 0:
        return False
    bbox = item.get("bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return False
    x1, y1, x2, y2 = (int(round(float(v))) for v in bbox)
    x1 = max(0, min(w - 1, x1))
    y1 = max(0, min(h - 1, y1))
    x2 = max(0, min(w, x2))
    y2 = max(0, min(h, y2))
    bw = x2 - x1
    bh = y2 - y1
    if bw < 8 or bh < 8:
        return False

    y1_rel = y1 / h
    y2_rel = y2 / h
    cy_rel = ((y1 + y2) * 0.5) / h
    min_y1 = 0.24 if y2_rel >= 0.76 else 0.30
    if y1_rel < min_y1 or not (0.20 <= cy_rel <= 0.86):
        return False

    aspect = bw / bh
    max_aspect = 2.10 if y2_rel >= 0.58 else 1.65
    if not (0.52 <= aspect <= max_aspect):
        return False

    tam_rel = max(bw / w, bh / h)
    area_rel = (bw * bh) / (w * h)
    max_tam_rel = min(0.46, 0.13 + max(0.0, y2_rel - 0.38) * 0.90)
    if not (0.0007 <= area_rel <= 0.38) or tam_rel > max_tam_rel:
        return False
    if y2_rel > 0.66 and tam_rel < 0.045:
        return False

    px = int(bw * 0.15)
    py = int(bh * 0.15)
    cx1 = min(x2 - 1, max(x1, x1 + px))
    cy1 = min(y2 - 1, max(y1, y1 + py))
    cx2 = max(cx1 + 1, min(x2, x2 - px))
    cy2 = max(cy1 + 1, min(y2, y2 - py))
    crop = frame[y1:y2, x1:x2] if (cx2 - cx1) < 4 or (cy2 - cy1) < 4 else frame[cy1:cy2, cx1:cx2]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    s_p75 = float(np.percentile(hsv[:, :, 1], 75))
    v_med = float(hsv[:, :, 2].mean())
    min_s = 36.0 if v_med < 95.0 else (46.0 if v_med >= 170.0 else 42.0)
    if exigir_cor_forte:
        min_s += 8.0
    return v_med >= 22.0 and s_p75 >= min_s


def anotar_pistas(image, pistas):
    """Desenha marcacoes discretas em ambar para pistas distantes (>= 28%)."""
    if not pistas:
        return image
    out = image.copy()
    cor = (80, 200, 245)
    for item in pistas:
        bbox = item.get("bbox")
        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
            continue
        x1, y1, x2, y2 = (int(round(float(v))) for v in bbox)
        pct = int(round(float(item.get("confianca", 0.0)) * 100))
        cv2.rectangle(out, (x1, y1), (x2, y2), cor, 1)
        cv2.putText(
            out,
            f"pista {pct}%",
            (x1, max(14, y1 - 5)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            cor,
            1,
            cv2.LINE_AA,
        )
    return out


def encode_jpeg(image):
    ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        raise RuntimeError("Nao foi possivel codificar a imagem.")
    return jpeg.tobytes()


class Saida:
    """Latest annotated frame and its detections, safe for concurrent readers."""

    def __init__(self, modelo, conf=0.70):
        self.condition = threading.Condition()
        self.jpeg = None
        self.sequence = 0
        self.conf = round(float(conf), 2)
        self.estado = {
            "pronto": False,
            "erro": None,
            "modelo": Path(modelo).name,
            "conf": self.conf,
            "somente_cubo": True,
            "timestamp": 0.0,
            "idade_s": None,
            "largura": 0,
            "altura": 0,
            "fps_camera": 0.0,
            "fps_deteccao": 0.0,
            "deteccoes": [],
            "pistas": [],
        }

    def obter_conf(self):
        with self.condition:
            return self.conf

    def atualizar_conf(self, conf):
        valor = round(float(conf), 2)
        if not 0.05 <= valor <= 0.99:
            raise ValueError("Confianca deve estar entre 0.05 e 0.99.")
        with self.condition:
            self.conf = valor
            self.estado["conf"] = valor
            return valor

    def publicar(self, jpeg, timestamp, deteccoes, largura, altura, fps_camera, fps_deteccao, pistas=None):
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
                pistas=list(pistas or []),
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
    def __init__(self, fonte, modelo, conf, imgsz, saida, api_pi=None):
        self.fonte, self.modelo, self.conf, self.imgsz = fonte, modelo, conf, imgsz
        self.saida = saida
        self.api_pi = api_pi
        self.parar = threading.Event()
        self.camera = None
        self.worker = None
        self.pusher = None

    def iniciar(self):
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()
        if self.api_pi:
            self.pusher = threading.Thread(target=self._push_visao, daemon=True)
            self.pusher.start()

    def _push_visao(self):
        sequencia = -1
        ultimo_envio = 0.0
        while not self.parar.is_set():
            with self.saida.condition:
                novo = self.saida.condition.wait_for(
                    lambda: self.parar.is_set() or self.saida.sequence != sequencia,
                    timeout=0.5,
                )
                if self.parar.is_set():
                    return
                if not novo:
                    continue
                _, sequencia, estado = self.saida.instantaneo()
            if not estado.get("pronto"):
                continue
            agora = time.monotonic()
            if agora - ultimo_envio < 0.10:
                continue
            ultimo_envio = agora
            payload = json.dumps({
                "pronto": True,
                "sequencia": sequencia,
                "timestamp": estado.get("timestamp"),
                "largura": estado.get("largura", 640),
                "altura": estado.get("altura", 480),
                "conf": estado.get("conf"),
                "deteccoes": estado.get("deteccoes", []),
                "pistas": estado.get("pistas", []),
            }, ensure_ascii=False, allow_nan=False).encode("utf-8")
            req = urllib.request.Request(
                self.api_pi,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=0.6) as resp:
                    resp.read()
            except Exception:
                pass

    def _run(self):
        try:
            import torch

            device = "0" if torch.cuda.is_available() else "cpu"
            model = load_trained_model(self.modelo)
        except Exception as exc:
            self.saida.falhar(str(exc))
            return

        args = SimpleNamespace(backend="treinado", conf=self.saida.obter_conf(), imgsz=self.imgsz)
        while not self.parar.is_set():
            camera = None
            try:
                camera = LatestCamera(self.fonte).start()
                self.camera = camera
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
                ultima = -1
                while not self.parar.is_set():
                    frame, timestamp, sequencia, fps_camera, erro = camera.snapshot()
                    if erro:
                        raise RuntimeError(erro)
                    if frame is None or sequencia == ultima:
                        self.parar.wait(0.01)
                        continue
                    ultima = sequencia
                    limiar = self.saida.obter_conf()
                    args.conf = min(limiar, LIMIAR_PISTA_MIN)
                    brutas, _, fps = infer(model, frame, timestamp, args, device)
                    deteccoes = [
                        item for item in brutas
                        if cubo_colorido_no_piso(frame, item, limiar)
                    ]
                    pistas = [
                        item for item in brutas
                        if float(item.get("confianca", 0.0)) <= limiar
                        and cubo_colorido_no_piso(frame, item, LIMIAR_PISTA_MIN, exigir_cor_forte=True)
                    ]
                    anotada = anotar_pistas(annotate_image(frame, deteccoes), pistas)
                    jpeg = encode_jpeg(anotada)
                    altura, largura = frame.shape[:2]
                    self.saida.publicar(jpeg, timestamp, deteccoes, largura, altura,
                                        fps_camera, fps, pistas=pistas)
            except Exception as exc:
                self.saida.falhar(str(exc))
            finally:
                if camera is not None:
                    camera.close()
                self.camera = None
            if not self.parar.is_set():
                self.parar.wait(1.5)

    def fechar(self):
        self.parar.set()
        with self.saida.condition:
            self.saida.condition.notify_all()
        if self.worker is not None:
            self.worker.join(timeout=10)
        if self.pusher is not None:
            self.pusher.join(timeout=2)


def handler_for(saida):
    class Handler(BaseHTTPRequestHandler):
        def cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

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

        def do_POST(self):
            rota = self.path.split("?", 1)[0]
            if rota != "/config":
                return self.json(404, {"error": "Rota indisponivel."})
            try:
                tamanho = int(self.headers.get("Content-Length", 0))
                if not 0 < tamanho <= 256:
                    raise ValueError("Tamanho invalido.")
                corpo = json.loads(self.rfile.read(tamanho))
                if "conf" in corpo:
                    valor = float(corpo["conf"])
                elif "conf_pct" in corpo:
                    valor = float(corpo["conf_pct"]) / 100.0
                else:
                    raise ValueError("Informe conf ou conf_pct.")
                conf = saida.atualizar_conf(valor)
            except (ValueError, KeyError, TypeError) as exc:
                return self.json(400, {"error": str(exc)})
            self.json(200, {"ok": True, "conf": conf})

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
    cli.add_argument("--conf", type=float, default=0.70)
    cli.add_argument("--imgsz", type=int, default=640)
    cli.add_argument("--bind", default="0.0.0.0")
    cli.add_argument("--porta", type=int, default=8090)
    cli.add_argument("--api-pi", default=None,
                     help="URL /api/visao do painel no Pi (padrao: deriva da --fonte na porta 8080)")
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

    api_pi = args.api_pi
    if api_pi is None and isinstance(fonte, str):
        parsed = urlparse(fonte)
        if parsed.hostname:
            api_pi = f"http://{parsed.hostname}:8080/api/visao"

    saida = Saida(args.modelo, args.conf)
    servico = Servico(fonte, args.modelo, args.conf, args.imgsz, saida, api_pi=api_pi)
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
