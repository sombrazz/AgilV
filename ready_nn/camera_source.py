"""Capture continuously, keeping only the latest frame."""
import os
import threading
import time

import cv2


class LatestCamera:
    def __init__(self, source):
        self.source = source
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.frame = None
        self.timestamp = 0
        self.sequence = 0
        self.fps = 0
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def snapshot(self):
        with self.lock:
            return (None if self.frame is None else self.frame.copy(),
                    self.timestamp, self.sequence, self.fps, self.error)

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=6)

    def _run(self):
        cap = None
        try:
            if isinstance(self.source, str):
                cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG, [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000])
            else:
                backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if os.name == "nt" else [cv2.CAP_ANY]
                for backend in backends:
                    cap = cv2.VideoCapture(self.source, backend)
                    if cap.isOpened():
                        break
                    cap.release()
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                cap.set(cv2.CAP_PROP_FPS, 30)
            if not cap.isOpened():
                raise RuntimeError("Nao foi possivel abrir a camera. Confira endereco, rede e permissoes.")
            previous = time.perf_counter()
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("A transmissao parou. Confira o Raspberry e reconecte.")
                now = time.perf_counter()
                with self.lock:
                    self.frame = frame
                    self.timestamp = time.time()  # notebook receive time, not sensor time
                    self.sequence += 1
                    instant = 1 / max(now-previous, 1e-6)
                    self.fps = instant if self.sequence == 1 else .9*self.fps + .1*instant
                previous = now
        except Exception as exc:
            with self.lock:
                self.error = str(exc)
        finally:
            if cap is not None:
                cap.release()
