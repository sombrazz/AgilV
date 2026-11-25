"""Detector local de formas para camera USB/notebook. Q ou ESC para sair."""
import os
os.environ.setdefault("YOLO_AUTOINSTALL", "false")

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent
TRAINED_MODEL = ROOT / "train" / "runs" / "shapes_yolo11n" / "weights" / "best.pt"
if not TRAINED_MODEL.is_file():
    TRAINED_MODEL = ROOT.parent / "train" / "runs" / "shapes_yolo11n" / "weights" / "best.pt"
TRAINED_LABELS = {"ball": "esfera", "sphere": "esfera", "cube": "cubo",
                  "cylinder": "cilindro", "cone": "cone", "pyramid": "piramide",
                  "cuboid": "paralelepipedo"}
PROMPTS = ["a cube shaped object", "a pyramid shaped object", "a cylinder shaped object",
           "a spherical object", "a cone shaped object", "an elongated rectangular box"]
NAMES = ["cubo", "piramide", "cilindro", "esfera", "cone", "paralelepipedo"]
WINDOW = "AGV - detector de formas | Q: sair"


def annotate_image(image, detections):
    canvas = image.copy()
    palette = [(50, 210, 70), (0, 180, 255), (240, 160, 60),
               (200, 80, 220), (70, 220, 220), (220, 120, 90)]
    labels = sorted({item["forma"] for item in detections})
    colors = {name: palette[i % len(palette)] for i, name in enumerate(labels)}
    height, width = canvas.shape[:2]
    scale = max(.5, min(width / 1600, 1.0))
    for index, item in enumerate(detections, 1):
        x1, y1, x2, y2 = item["bbox"]
        color = colors[item["forma"]]
        text = f"{index}. {item['forma']} {item['confianca']:.0%}"
        (tw, th), baseline = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        left = max(0, min(x1, width-tw-8))
        top = max(0, min(y1-th-baseline-8, height-th-baseline-8))
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        cv2.rectangle(canvas, (left, top), (left+tw+8, top+th+baseline+8), color, -1)
        cv2.putText(canvas, text, (left+4, top+th+4), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, (15, 15, 15), 2, cv2.LINE_AA)
    return canvas


def load_trained_model(path=None):
    from ultralytics import YOLO
    path = Path(path) if path is not None else TRAINED_MODEL
    if not path.is_file():
        raise RuntimeError(f"Pesos treinados nao encontrados: {path}")
    model = YOLO(str(path))
    if model.task != "detect":
        raise RuntimeError("O modelo selecionado precisa ser de deteccao de objetos.")
    return model


def load_model(path):
    from ultralytics import YOLOWorld
    if not path.is_file():
        raise RuntimeError(f"Modelo nao encontrado: {path}")
    cache = ROOT / "solidos3d-world.pt"
    if path.resolve() == (ROOT / "yolov8s-worldv2.pt").resolve() and cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
        cached = YOLOWorld(str(cache))
        if list(cached.names.values()) == PROMPTS:
            return cached
    model = YOLOWorld(str(path))
    print("Preparando classes. Na primeira execucao, o CLIP pode baixar seus pesos.", flush=True)
    model.set_classes(PROMPTS)
    if path.resolve() == (ROOT / "yolov8s-worldv2.pt").resolve():
        temporary = cache.with_name("solidos3d-world.tmp.pt")
        model.save(str(temporary))
        temporary.replace(cache)
    return model


def infer(model, frame, timestamp, args, device):
    start = time.perf_counter()
    if args.backend == "roboflow":
        from roboflow_backend import parse_predictions
        result = model.infer(frame, model_id=args.model_id)
        detections = parse_predictions(result, frame.shape[1], frame.shape[0])
        detections = [item for item in detections if item["confianca"] >= args.conf]
    else:
        result = model.predict(frame, conf=args.conf, imgsz=args.imgsz, device=device,
                               agnostic_nms=True, verbose=False)[0]
        trained = args.backend == "treinado"
        detections = [{"forma": TRAINED_LABELS.get(result.names[int(box.cls.item())].lower(),
                                                 result.names[int(box.cls.item())]) if trained else NAMES[int(box.cls.item())],
                       "classe_original": result.names[int(box.cls.item())],
                       "confianca": round(float(box.conf.item()), 4),
                       "bbox": [int(v) for v in box.xyxy[0].tolist()],
                       "origem": "treinado" if trained else "yolo"} for box in result.boxes]
    # Coordinates belong to the captured image, not the later display frame.
    h, w = frame.shape[:2]
    for item in detections:
        x1, y1, x2, y2 = item["bbox"]
        cx, cy = (x1+x2)//2, (y1+y2)//2
        item["centro_px"] = [cx, cy]
        item["erro_horizontal"] = round((cx-w/2)/(w/2), 3)
        item["area_relativa"] = round((x2-x1)*(y2-y1)/(w*h), 4)
    return detections, timestamp, 1 / max(time.perf_counter()-start, 1e-6)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--backend", choices=["yolo", "roboflow", "treinado"], default="yolo")
    parser.add_argument("--model-id", default="3d-shapes-aerrd/2")
    parser.add_argument("--intervalo-api", type=float, default=.5, help="Intervalo minimo entre envios ao Roboflow, em segundos")
    parser.add_argument("--imagem", type=Path, help="Testar uma foto em vez da camera")
    parser.add_argument("--saida", type=Path, help="Caminho da foto com as deteccoes desenhadas")
    parser.add_argument("--modelo", type=Path, help="Pesos locais; padrao depende do backend")
    parser.add_argument("--conf", type=float, default=.35)
    parser.add_argument("--imgsz", type=int, default=416)
    parser.add_argument("--device", default="auto", help="auto, cpu ou indice CUDA (0)")
    parser.add_argument("--json", type=Path, help="Arquivo atualizado com as deteccoes do quadro atual")
    parser.add_argument("--frames", type=int, default=0, help="Limite de quadros; 0 = ilimitado")
    parser.add_argument("--sem-janela", action="store_true")
    args = parser.parse_args()
    if not 0 < args.conf <= 1 or args.imgsz < 32 or args.frames < 0 or args.intervalo_api < 0:
        parser.error("Confira --conf (0 a 1), --imgsz e --frames.")
    cap = None
    executor = None
    try:
        if args.backend == "roboflow":
            from roboflow_backend import load_client
            model = load_client(args.conf)
            device = "Roboflow API"
            print("Enviando imagens ao Roboflow; uma requisicao por vez.", flush=True)
        else:
            import torch
            device = ("0" if torch.cuda.is_available() else "cpu") if args.device == "auto" else args.device
            model = load_trained_model(args.modelo) if args.backend == "treinado" else load_model(args.modelo or ROOT / "yolov8s-worldv2.pt")
        print(f"Inferencia: {device}, imgsz={args.imgsz}, limiar={args.conf}", flush=True)
        if args.imagem:
            image = cv2.imread(str(args.imagem))
            if image is None:
                raise RuntimeError(f"Nao foi possivel abrir a imagem: {args.imagem}")
            detections, timestamp, fps = infer(model, image, time.time(), args, device)
            payload = {"timestamp": timestamp, "largura": image.shape[1], "altura": image.shape[0],
                       "deteccoes": detections, "tempo_total_ms": round(1000/fps, 1)}
            output = args.saida or args.imagem.with_name(args.imagem.stem + "_deteccoes.jpg")
            if output.resolve() == args.imagem.resolve():
                raise RuntimeError("Escolha uma saida diferente da foto original.")
            output.parent.mkdir(parents=True, exist_ok=True)
            if not cv2.imwrite(str(output), annotate_image(image, detections)):
                raise RuntimeError(f"Nao foi possivel salvar a imagem: {output}")
            print(f"Imagem salva: {output.resolve()}")
            print(f"{len(detections)} deteccoes | tempo: {1000/fps:.0f} ms")
            if args.json:
                args.json.parent.mkdir(parents=True, exist_ok=True)
                args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            if not args.sem_janela and os.name == "nt":
                os.startfile(str(output.resolve()))
            return 0
        backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if os.name == "nt" else [cv2.CAP_ANY]
        frame = None
        for backend in backends:
            cap = cv2.VideoCapture(args.camera, backend)
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FPS, 30)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                ok, frame = cap.read()
                if ok:
                    break
            cap.release()
            frame = None
        if frame is None:
            raise RuntimeError("Camera indisponivel. Feche outros apps, confira permissoes ou use --camera 1.")
        print(f"Camera {args.camera} aberta. Modo: {args.backend}. Q/ESC para sair.", flush=True)
        executor = ThreadPoolExecutor(max_workers=1)
        pending = None
        submitted_frame = None
        result_frame = None
        detections = []
        result_timestamp = 0.0
        detection_fps = 0.0
        count = 0
        last_frame_time = time.perf_counter()
        camera_fps = 0.0
        last_submission = -float("inf")
        while True:
            now = time.perf_counter()
            interval = now - last_frame_time
            last_frame_time = now
            if count:
                camera_fps = .9 * camera_fps + .1 / max(interval, 1e-6)
            updated = False
            if pending is not None and pending.done():
                detections, result_timestamp, detection_fps = pending.result()
                result_frame = submitted_frame
                pending = None
                updated = True
            # Only one inference in flight: never accumulate old camera frames.
            interval = args.intervalo_api if args.backend == "roboflow" else 0
            if pending is None and now - last_submission >= interval:
                submitted_frame = frame.copy()
                pending = executor.submit(infer, model, submitted_frame, time.time(), args, device)
                last_submission = now
            remote = args.backend == "roboflow"
            visible = detections if remote or time.time() - result_timestamp <= 1.0 else []
            canvas = result_frame.copy() if remote and result_frame is not None else frame
            if remote and result_frame is None:
                visible = []
            h, w = frame.shape[:2]
            for item in visible:
                x1, y1, x2, y2 = item["bbox"]
                cx, cy = (x1+x2)//2, (y1+y2)//2
                item["centro_px"] = [cx, cy]
                item["erro_horizontal"] = round((cx-w/2)/(w/2), 3)
                item["area_relativa"] = round((x2-x1)*(y2-y1)/(w*h), 4)
                label = item["forma"]
                if item["confianca"] is not None:
                    label += f" {item['confianca']:.0%}"
                cv2.rectangle(canvas, (x1,y1), (x2,y2), (0,230,80), 2)
                cv2.circle(canvas, (cx,cy), 4, (0,0,255), -1)
                cv2.putText(canvas, label, (x1,max(20,y1-8)), cv2.FONT_HERSHEY_SIMPLEX, .6, (0,230,80), 2)
            if args.json and updated:
                payload = {"timestamp": result_timestamp, "largura": w, "altura": h, "deteccoes": detections}
                args.json.parent.mkdir(parents=True, exist_ok=True)
                temporary = args.json.with_suffix(args.json.suffix + ".tmp")
                temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                temporary.replace(args.json)
            cv2.putText(frame, f"Camera: {camera_fps:.1f} FPS | {args.backend}: {detection_fps:.1f} FPS | Q: sair", (10,25), cv2.FONT_HERSHEY_SIMPLEX, .55, (0,220,255), 2)
            if not args.sem_janela:
                cv2.imshow(WINDOW, frame)
                if remote and result_frame is not None:
                    age = time.time() - result_timestamp
                    cv2.putText(canvas, f"Captura ha {age:.1f}s | {len(visible)} objeto(s)", (10,25), cv2.FONT_HERSHEY_SIMPLEX, .55, (0,220,255), 2)
                    cv2.imshow("Roboflow - ultima analise", canvas)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27) or cv2.getWindowProperty(WINDOW, cv2.WND_PROP_VISIBLE) < 1:
                    break
            count += 1
            if args.frames and count >= args.frames:
                break
            ok, frame = cap.read()
            if not ok:
                raise RuntimeError("A camera parou de fornecer imagens.")
        print(f"Concluido: {count} quadros processados.")
        return 0
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"ERRO: {exc}")
        return 1
    finally:
        if executor is not None:
            executor.shutdown(wait=True, cancel_futures=True)
        if cap is not None:
            cap.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    raise SystemExit(main())
