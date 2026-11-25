"""Desktop controls for notebook or Raspberry Pi camera detection."""
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox
from types import SimpleNamespace
from pathlib import Path

import cv2
from PIL import Image, ImageTk

from camera_source import LatestCamera
from detector import ROOT, TRAINED_MODEL, load_model, load_trained_model, infer, annotate_image

MODELS = {
    "Meu YOLO11n treinado (local)": "treinado",
    "YOLO-World local": "yolo",
    "Roboflow - 3d-shapes-aerrd/2 (API)": "roboflow",
    "Somente camera (sem deteccao)": "preview",
}


class Panel:
    def __init__(self, root):
        self.root = root
        self.root.title("AGV - Cameras e modelos")
        self.root.geometry("1200x760")
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.worker = None
        self.camera = None
        self.latest = None
        self.analysis = None
        self.analysis_time = 0
        self.inference_fps = 0
        self.status_text = "Escolha a camera e o modelo e clique em Iniciar."
        controls = ttk.Frame(root, padding=12)
        controls.pack(fill="x")
        self.model = tk.StringVar(value="Meu YOLO11n treinado (local)" if TRAINED_MODEL.is_file() else "YOLO-World local")
        self.source = tk.StringVar(value="Raspberry / stream de rede")
        self.address = tk.StringVar(value="http://raspberrypi.local:8000/stream.mjpg")
        self.index = tk.StringVar(value="0")
        self.confidence = tk.StringVar(value="0.35")
        for col, text in enumerate(["Modelo", "Camera", "Indice USB", "Confianca minima"]):
            ttk.Label(controls, text=text).grid(row=0, column=col, sticky="w", padx=5)
        self.model_box = ttk.Combobox(controls, textvariable=self.model, values=list(MODELS), state="readonly", width=38)
        self.model_box.grid(row=1, column=0, padx=5)
        self.source_box = ttk.Combobox(controls, textvariable=self.source, values=["Raspberry / stream de rede", "Notebook / USB"], state="readonly", width=27)
        self.source_box.grid(row=1, column=1, padx=5)
        self.index_box = ttk.Combobox(controls, textvariable=self.index, values=["0", "1", "2", "3"], state="readonly", width=8)
        self.index_box.grid(row=1, column=2, padx=5)
        self.conf_box = ttk.Entry(controls, textvariable=self.confidence, width=10)
        self.conf_box.grid(row=1, column=3, padx=5)
        ttk.Label(controls, text="Endereco do Raspberry (HTTP MJPEG ou RTSP)").grid(row=2, column=0, columnspan=4, sticky="w", padx=5, pady=(10,0))
        self.url_box = ttk.Entry(controls, textvariable=self.address, width=90)
        self.url_box.grid(row=3, column=0, columnspan=4, sticky="ew", padx=5)
        buttons = ttk.Frame(root, padding=(12,0,12,8))
        buttons.pack(fill="x")
        self.start_button = ttk.Button(buttons, text="Iniciar", command=self.start)
        self.start_button.pack(side="left", padx=5)
        self.stop_button = ttk.Button(buttons, text="Parar", command=self.stop, state="disabled")
        self.stop_button.pack(side="left", padx=5)
        ttk.Button(buttons, text="Salvar foto do ambiente", command=self.save_photo).pack(side="left", padx=5)
        ttk.Label(buttons, text="Para trocar modelo ou camera: Parar, selecionar e Iniciar.").pack(side="left", padx=12)
        ttk.Label(root, text="Roboflow envia imagens para a nuvem. YOLO local processa no notebook.").pack(anchor="w", padx=18)
        views = ttk.Frame(root, padding=12)
        views.pack(fill="both", expand=True)
        views.columnconfigure(0, weight=1)
        views.columnconfigure(1, weight=1)
        views.rowconfigure(1, weight=1)
        ttk.Label(views, text="Camera ao vivo").grid(row=0, column=0)
        ttk.Label(views, text="Ultima imagem analisada (caixas correspondem a esta captura)").grid(row=0, column=1)
        self.live_view = ttk.Label(views, anchor="center", text="Aguardando camera")
        self.live_view.grid(row=1, column=0, sticky="nsew", padx=4)
        self.result_view = ttk.Label(views, anchor="center", text="Aguardando deteccao")
        self.result_view.grid(row=1, column=1, sticky="nsew", padx=4)
        self.status = ttk.Label(root, padding=12, wraplength=1150)
        self.status.pack(fill="x")
        self.inputs = [self.model_box, self.source_box, self.index_box, self.conf_box, self.url_box]
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(50, self.refresh)

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        try:
            conf = float(self.confidence.get().replace(",", "."))
            if not 0 < conf <= 1:
                raise ValueError("A confianca deve estar entre 0 e 1.")
            source = int(self.index.get()) if self.source.get() == "Notebook / USB" else self.address.get().strip()
            if isinstance(source, str) and not source.startswith(("http://", "https://", "rtsp://")):
                raise ValueError("Informe a URL completa do stream.")
        except ValueError as exc:
            messagebox.showerror("Configuracao", str(exc))
            return
        backend = MODELS[self.model.get()]
        self.stop_event.clear()
        with self.lock:
            self.latest = self.analysis = None
            self.analysis_time = 0
            self.inference_fps = 0
            self.status_text = "Conectando a camera..."
        self.result_view.configure(image="", text="Aguardando deteccao")
        self.result_view.image = None
        for widget in self.inputs:
            widget.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.worker = threading.Thread(target=self.run, args=(source, backend, conf), daemon=True)
        self.worker.start()

    def run(self, source, backend, conf):
        camera = LatestCamera(source).start()
        self.camera = camera
        try:
            # Connect before loading a model so network failures surface early.
            while not self.stop_event.wait(.02):
                frame, stamp, seq, _, error = camera.snapshot()
                if error:
                    raise RuntimeError(error)
                if frame is not None:
                    break
            if self.stop_event.is_set():
                return
            with self.lock:
                self.status_text = "Camera conectada. Preparando modelo..."
            model, device = None, "cpu"
            if backend in ("yolo", "treinado"):
                import torch
                device = "0" if torch.cuda.is_available() else "cpu"
                model = load_trained_model() if backend == "treinado" else load_model(ROOT / "yolov8s-worldv2.pt")
            elif backend == "roboflow":
                from roboflow_backend import load_client
                model = load_client(conf)
            args = SimpleNamespace(backend=backend, conf=conf, imgsz=640 if backend == "treinado" else 416, model_id="3d-shapes-aerrd/2")
            last_seq, last_submit = -1, 0
            while not self.stop_event.is_set():
                frame, stamp, seq, _, error = camera.snapshot()
                if error:
                    raise RuntimeError(error)
                if frame is None or seq == last_seq:
                    self.stop_event.wait(.01)
                    continue
                if backend == "preview":
                    with self.lock:
                        self.status_text = "Somente visualizacao. Use Salvar foto para coletar imagens."
                    self.stop_event.wait(.05)
                    continue
                if backend == "roboflow" and time.monotonic()-last_submit < .5:
                    self.stop_event.wait(.02)
                    continue
                last_seq, last_submit = seq, time.monotonic()
                detections, _, fps = infer(model, frame, stamp, args, device)
                annotated = annotate_image(frame, detections)
                with self.lock:
                    self.analysis = annotated
                    self.analysis_time = stamp
                    self.inference_fps = fps
                    self.status_text = f"{len(detections)} deteccoes | Modelo: {backend}"
        except Exception as exc:
            with self.lock:
                self.status_text = f"Erro: {exc}"
        finally:
            camera.close()
            self.camera = None

    def stop(self):
        self.stop_event.set()
        with self.lock:
            self.status_text = "Parando; aguardando captura ou requisicao em andamento..."
        self.stop_button.configure(state="disabled")

    @staticmethod
    def show(label, frame):
        image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        image.thumbnail((max(100,label.winfo_width()), max(100,label.winfo_height())), Image.Resampling.LANCZOS)
        photo = ImageTk.PhotoImage(image)
        label.configure(image=photo, text="")
        label.image = photo

    def refresh(self):
        camera = self.camera
        fps = 0
        if camera:
            frame, _, _, fps, _ = camera.snapshot()
            if frame is not None:
                with self.lock:
                    self.latest = frame
                self.show(self.live_view, frame)
        with self.lock:
            analysis, stamp, detection_fps, status = self.analysis, self.analysis_time, self.inference_fps, self.status_text
        if analysis is not None:
            self.show(self.result_view, analysis)
            status += f" | Analise: {detection_fps:.1f} FPS | Imagem recebida ha {time.time()-stamp:.1f}s"
        self.status.configure(text=f"{status} | Camera: {fps:.1f} FPS")
        if self.worker and not self.worker.is_alive():
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            for widget in self.inputs:
                widget.configure(state="readonly" if isinstance(widget, ttk.Combobox) else "normal")
        self.root.after(60, self.refresh)

    def save_photo(self):
        with self.lock:
            image = None if self.latest is None else self.latest.copy()
        if image is None:
            messagebox.showinfo("Foto", "Conecte uma camera primeiro.")
            return
        folder = ROOT / "capturas"
        folder.mkdir(exist_ok=True)
        path = folder / f"ambiente_{time.time_ns()}.jpg"
        if cv2.imwrite(str(path), image):
            with self.lock:
                self.status_text = f"Foto salva: {path}"
        else:
            messagebox.showerror("Foto", "Nao foi possivel salvar a foto.")

    def close(self):
        self.stop_event.set()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    Panel(root)
    root.mainloop()
