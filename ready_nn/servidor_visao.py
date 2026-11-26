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


def encode_jpeg(image, quality=75):
    ok, jpeg = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise RuntimeError("Nao foi possivel codificar a imagem.")
    return jpeg.tobytes()


def apply_flip(frame, flip):
    if flip == "180":
        return cv2.flip(frame, -1)
    if flip == "h":
        return cv2.flip(frame, 1)
    if flip == "v":
        return cv2.flip(frame, 0)
    return frame


class Saida:
    """Latest annotated frame and its detections, safe for concurrent readers."""

    def __init__(self, modelo, config=None):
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
            "candidatas": [],
            "config": dict(config) if config else {},
        }

    def publicar(self, jpeg, timestamp, deteccoes, largura, altura, fps_camera, fps_deteccao,
                 candidatas=None, config=None):
        with self.condition:
            self.jpeg = jpeg
            self.sequence += 1
            atualizacao = dict(
                pronto=True,
                erro=None,
                timestamp=timestamp,
                largura=largura,
                altura=altura,
                fps_camera=round(fps_camera, 1),
                fps_deteccao=round(fps_deteccao, 1),
                deteccoes=deteccoes,
            )
            if candidatas is not None:
                atualizacao["candidatas"] = candidatas
            if config is not None:
                atualizacao["config"] = dict(config)
            self.estado.update(atualizacao)
            self.condition.notify_all()

    def atualizar_config(self, config):
        with self.condition:
            self.estado["config"] = dict(config)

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


FORMAS_VALIDAS = ("cubo", "esfera", "cilindro")


def normalizar_formas(valor):
    if valor is None:
        return ["cubo"]
    if isinstance(valor, str):
        itens = [p.strip().lower() for p in valor.split(",") if p.strip()]
    elif isinstance(valor, (list, tuple, set)):
        itens = [str(p).strip().lower() for p in valor if str(p).strip()]
    else:
        raise ValueError("formas deve ser lista ou texto separado por virgula.")
    if not itens or "todas" in itens:
        return list(FORMAS_VALIDAS)
    aliases = {"cube": "cubo", "ball": "esfera", "sphere": "esfera", "cylinder": "cilindro"}
    resultado = []
    for item in itens:
        forma = aliases.get(item, item)
        if forma not in FORMAS_VALIDAS:
            raise ValueError(f"Forma invalida: {item}. Use cubo, esfera, cilindro ou todas.")
        if forma not in resultado:
            resultado.append(forma)
    return resultado


class Servico:
    def __init__(self, fonte, modelo, conf, imgsz, saida,
                 fps_deteccao=8.0, fps_stream=15.0, threads=2, flip="none", formas=None):
        self.fonte, self.modelo = fonte, modelo
        self.saida = saida
        self.threads = threads
        self._cfg_lock = threading.Lock()
        self.conf = conf
        self.imgsz = imgsz
        self.fps_deteccao = fps_deteccao
        self.fps_stream = fps_stream
        self.flip = flip
        self.formas = normalizar_formas(formas)
        self.saida.atualizar_config(self.config_atual())
        self.parar = threading.Event()
        self.camera = None
        self.infer_worker = None
        self.stream_worker = None
        self._det_lock = threading.Lock()
        self._deteccoes = []
        self._candidatas = []
        self._det_timestamp = 0.0
        self._fps_deteccao = 0.0
        self._erro_modelo = None

    def config_atual(self):
        with self._cfg_lock:
            return {
                "conf": round(self.conf, 2),
                "imgsz": self.imgsz,
                "fps_deteccao": self.fps_deteccao,
                "fps_stream": self.fps_stream,
                "flip": self.flip,
                "formas": list(self.formas),
            }

    def atualizar_config(self, dados):
        if not isinstance(dados, dict):
            raise ValueError("JSON invalido.")
        with self._cfg_lock:
            conf = self.conf
            imgsz = self.imgsz
            fps_deteccao = self.fps_deteccao
            fps_stream = self.fps_stream
            flip = self.flip
            formas = list(self.formas)
            if "conf" in dados and dados["conf"] is not None:
                conf = float(dados["conf"])
                if not 0.05 <= conf <= 0.99:
                    raise ValueError("conf deve estar entre 0.05 e 0.99.")
            if "imgsz" in dados and dados["imgsz"] is not None:
                imgsz = int(dados["imgsz"])
                if not 160 <= imgsz <= 640 or imgsz % 32 != 0:
                    raise ValueError("imgsz deve ser multiplo de 32 entre 160 e 640.")
            if "fps_deteccao" in dados and dados["fps_deteccao"] is not None:
                fps_deteccao = float(dados["fps_deteccao"])
                if not 0 <= fps_deteccao <= 30:
                    raise ValueError("fps_deteccao deve estar entre 0 e 30.")
            if "fps_stream" in dados and dados["fps_stream"] is not None:
                fps_stream = float(dados["fps_stream"])
                if not 0 <= fps_stream <= 30:
                    raise ValueError("fps_stream deve estar entre 0 e 30.")
            if "flip" in dados and dados["flip"] is not None:
                flip = str(dados["flip"])
                if flip not in ("none", "180", "h", "v"):
                    raise ValueError("flip deve ser none, 180, h ou v.")
            if "formas" in dados and dados["formas"] is not None:
                formas = normalizar_formas(dados["formas"])
            self.conf = conf
            self.imgsz = imgsz
            self.fps_deteccao = fps_deteccao
            self.fps_stream = fps_stream
            self.flip = flip
            self.formas = formas
        cfg = self.config_atual()
        self.saida.atualizar_config(cfg)
        print(
            f"[visao] config atualizada: conf={cfg['conf']:.2f}, formas={','.join(cfg['formas'])}, "
            f"imgsz={cfg['imgsz']}, fps_det={cfg['fps_deteccao'] or 'livre'}, flip={cfg['flip']}",
            flush=True,
        )
        return cfg

    def iniciar(self):
        self.camera = LatestCamera(self.fonte, reconnect=True).start()
        self.infer_worker = threading.Thread(target=self._infer_loop, daemon=True)
        self.stream_worker = threading.Thread(target=self._stream_loop, daemon=True)
        self.infer_worker.start()
        self.stream_worker.start()

    def _infer_loop(self):
        try:
            import torch

            device = "0" if torch.cuda.is_available() else "cpu"
            if device == "cpu" and self.threads > 0:
                torch.set_num_threads(self.threads)
            model = load_trained_model(self.modelo)
            cfg0 = self.config_atual()
            print(
                f"[visao] modelo pronto ({device}, imgsz={cfg0['imgsz']}, conf={cfg0['conf']:.2f}, "
                f"max_det_fps={cfg0['fps_deteccao'] or 'livre'}, threads={self.threads or 'auto'})",
                flush=True,
            )
            ultima = -1
            ultimo_log = 0.0
            ultimo_resumo = None
            fps_suave = 0.0
            while not self.parar.is_set():
                inicio = time.perf_counter()
                cfg = self.config_atual()
                frame, timestamp, sequencia, fps_camera, _ = self.camera.snapshot(copy=True)
                if frame is None or sequencia == ultima:
                    self.parar.wait(0.015)
                    continue
                ultima = sequencia
                if cfg["flip"] != "none":
                    frame = apply_flip(frame, cfg["flip"])
                probe_conf = min(cfg["conf"], 0.10)
                args = SimpleNamespace(backend="treinado", conf=probe_conf, imgsz=cfg["imgsz"])
                todas, _, fps_inst = infer(model, frame, timestamp, args, device)
                permitidas = set(cfg["formas"])
                filtradas = [d for d in todas if d["forma"] in permitidas]
                deteccoes = [d for d in filtradas if d["confianca"] >= cfg["conf"]]
                candidatas = sorted(
                    (d for d in filtradas if d["confianca"] < cfg["conf"]),
                    key=lambda item: item["confianca"],
                    reverse=True,
                )[:3]
                fps_suave = fps_inst if fps_suave == 0.0 else 0.8 * fps_suave + 0.2 * fps_inst
                with self._det_lock:
                    self._deteccoes = deteccoes
                    self._candidatas = candidatas
                    self._det_timestamp = time.time()
                    self._fps_deteccao = fps_suave
                agora = time.monotonic()
                resumo = tuple((d["forma"], round(d["confianca"], 2)) for d in deteccoes)
                if resumo != ultimo_resumo or agora - ultimo_log >= 3.0:
                    ultimo_resumo = resumo
                    ultimo_log = agora
                    if deteccoes:
                        txt = ", ".join(f"{d['forma']} {d['confianca']:.0%}" for d in deteccoes)
                        print(f"[visao] cam={fps_camera:.1f} FPS | yolo={fps_suave:.1f} FPS | {txt}", flush=True)
                    elif candidatas:
                        cand = ", ".join(f"{d['forma']} {d['confianca']:.0%}" for d in candidatas)
                        print(
                            f"[visao] cam={fps_camera:.1f} FPS | yolo={fps_suave:.1f} FPS | "
                            f"nenhuma >= {cfg['conf']:.0%} (abaixo do limiar: {cand})",
                            flush=True,
                        )
                    else:
                        print(
                            f"[visao] cam={fps_camera:.1f} FPS | yolo={fps_suave:.1f} FPS | nenhum objeto",
                            flush=True,
                        )
                intervalo = (1.0 / cfg["fps_deteccao"]) if cfg["fps_deteccao"] > 0 else 0.0
                if intervalo > 0:
                    restante = intervalo - (time.perf_counter() - inicio)
                    if restante > 0:
                        self.parar.wait(restante)
        except Exception as exc:
            with self._det_lock:
                self._erro_modelo = str(exc)
            self.saida.falhar(str(exc))
            print(f"[visao] ERRO no modelo: {exc}", flush=True)

    def _stream_loop(self):
        ultima = -1
        ultimo_erro = None
        while not self.parar.is_set():
            inicio = time.perf_counter()
            cfg = self.config_atual()
            with self._det_lock:
                erro_modelo = self._erro_modelo
                fresco = (time.time() - self._det_timestamp) <= 1.2
                deteccoes = list(self._deteccoes) if fresco else []
                candidatas = list(self._candidatas) if fresco else []
                fps_deteccao = self._fps_deteccao
            if erro_modelo:
                return
            frame, timestamp, sequencia, fps_camera, erro_cam = self.camera.snapshot(copy=True)
            if erro_cam and (frame is None or time.time() - timestamp > 2.5):
                if erro_cam != ultimo_erro:
                    ultimo_erro = erro_cam
                    print(f"[visao] aguardando camera: {erro_cam}", flush=True)
                self.saida.falhar(erro_cam)
                self.parar.wait(0.2)
                continue
            if frame is None or sequencia == ultima:
                self.parar.wait(0.015)
                continue
            ultimo_erro = None
            ultima = sequencia
            if cfg["flip"] != "none":
                frame = apply_flip(frame, cfg["flip"])
            anotada = annotate_image(frame, deteccoes) if deteccoes else frame
            jpeg = encode_jpeg(anotada)
            altura, largura = frame.shape[:2]
            self.saida.publicar(jpeg, timestamp, deteccoes, largura, altura,
                                fps_camera, fps_deteccao,
                                candidatas=candidatas, config=cfg)
            intervalo = (1.0 / cfg["fps_stream"]) if cfg["fps_stream"] > 0 else 0.0
            if intervalo > 0:
                restante = intervalo - (time.perf_counter() - inicio)
                if restante > 0:
                    self.parar.wait(restante)

    def fechar(self):
        self.parar.set()
        if self.camera is not None:
            self.camera.close()
            self.camera = None
        for worker in (self.stream_worker, self.infer_worker):
            if worker is not None:
                worker.join(timeout=5)


def handler_for(saida, servico=None):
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
            self.send_header("Access-Control-Max-Age", "600")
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
            if rota == "/config":
                cfg = servico.config_atual() if servico is not None else saida.instantaneo()[2].get("config", {})
                return self.json(200, {"ok": True, "config": cfg})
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

        def do_POST(self):
            rota = self.path.split("?", 1)[0]
            if rota != "/config":
                return self.json(404, {"erro": "Rota indisponivel."})
            if servico is None:
                return self.json(503, {"erro": "Configuracao indisponivel."})
            try:
                tamanho = int(self.headers.get("Content-Length", 0))
                if not 0 < tamanho <= 2048:
                    raise ValueError("Corpo da requisicao invalido.")
                dados = json.loads(self.rfile.read(tamanho).decode("utf-8"))
                cfg = servico.atualizar_config(dados)
            except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
                return self.json(400, {"erro": str(exc)})
            return self.json(200, {"ok": True, "config": cfg})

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
                            timeout=5,
                        )
                        if not pronto:
                            if saida.jpeg is None:
                                continue
                            frame = saida.jpeg
                        else:
                            frame, sequencia = saida.jpeg, saida.sequence
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError, OSError):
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
    cli.add_argument("--conf", type=float, default=0.90)
    cli.add_argument("--formas", default="cubo",
                     help="Formas aceitas separadas por virgula (cubo,esfera,cilindro ou todas)")
    cli.add_argument("--imgsz", type=int, default=416)
    cli.add_argument("--fps-deteccao", type=float, default=8.0,
                     help="Limite de inferencias por segundo (0 = livre)")
    cli.add_argument("--fps-stream", type=float, default=15.0,
                     help="Limite de FPS do stream anotado enviado ao navegador (0 = livre)")
    cli.add_argument("--threads", type=int, default=2,
                     help="Threads de CPU do PyTorch (0 = padrao)")
    cli.add_argument("--flip", choices=("none", "180", "h", "v"), default="none",
                     help="Inverter imagem se a camera estiver rotacionada")
    cli.add_argument("--bind", default="127.0.0.1")
    cli.add_argument("--porta", type=int, default=8090)
    args = cli.parse_args()
    if not 0 < args.conf <= 1:
        cli.error("--conf deve estar entre 0 e 1.")
    if args.imgsz < 32:
        cli.error("--imgsz deve ser pelo menos 32.")
    if args.fps_deteccao < 0 or args.fps_stream < 0 or args.threads < 0:
        cli.error("--fps-deteccao, --fps-stream e --threads nao podem ser negativos.")
    if not 1 <= args.porta <= 65535:
        cli.error("--porta invalida.")
    fonte = args.usb if args.usb is not None else args.fonte
    if isinstance(fonte, str) and not fonte.startswith(("http://", "https://", "rtsp://")):
        cli.error("Informe uma URL http(s)/rtsp ou use --usb.")
    if not args.modelo.is_file():
        cli.error(f"Pesos nao encontrados: {args.modelo}")

    try:
        formas = normalizar_formas(args.formas)
    except ValueError as exc:
        cli.error(str(exc))

    saida = Saida(args.modelo)
    servico = Servico(
        fonte, args.modelo, args.conf, args.imgsz, saida,
        fps_deteccao=args.fps_deteccao,
        fps_stream=args.fps_stream,
        threads=args.threads,
        flip=args.flip,
        formas=formas,
    )
    servidor = ThreadingHTTPServer((args.bind, args.porta), handler_for(saida, servico))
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
