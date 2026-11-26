"""Capture continuously, keeping only the latest frame."""
import os
import threading
import time
import urllib.request

import cv2
import numpy as np

SOI = b"\xff\xd8"
EOI = b"\xff\xd9"
MAX_MJPEG_BUFFER = 4 * 1024 * 1024


class LatestCamera:
    def __init__(self, source, reconnect=False):
        self.source = source
        self.reconnect = reconnect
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

    def snapshot(self, copy=True):
        with self.lock:
            frame = None if self.frame is None else (self.frame.copy() if copy else self.frame)
            return (frame, self.timestamp, self.sequence, self.fps, self.error)

    def close(self):
        self.stop_event.set()
        self.thread.join(timeout=6)

    def _publish(self, frame, previous):
        now = time.perf_counter()
        with self.lock:
            self.frame = frame
            self.timestamp = time.time()  # notebook receive time, not sensor time
            self.sequence += 1
            self.error = None
            instant = 1 / max(now - previous, 1e-6)
            self.fps = instant if self.sequence == 1 else .9 * self.fps + .1 * instant
        return now

    def _run_http_mjpeg(self):
        request = urllib.request.Request(
            self.source,
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            buffer = bytearray()
            previous = time.perf_counter()
            while not self.stop_event.is_set():
                chunk = response.read(16384)
                if not chunk:
                    raise RuntimeError("A transmissao parou. Confira o Raspberry e reconecte.")
                buffer.extend(chunk)
                latest_jpg = None
                while True:
                    start = buffer.find(SOI)
                    if start < 0:
                        if len(buffer) > 2:
                            del buffer[:-2]
                        break
                    if start > 0:
                        del buffer[:start]
                    end = buffer.find(EOI, 2)
                    if end < 0:
                        if len(buffer) > MAX_MJPEG_BUFFER:
                            buffer.clear()
                        break
                    latest_jpg = bytes(buffer[:end + 2])
                    del buffer[:end + 2]
                if latest_jpg is None:
                    continue
                frame = cv2.imdecode(np.frombuffer(latest_jpg, np.uint8), cv2.IMREAD_COLOR)
                if frame is not None:
                    previous = self._publish(frame, previous)

    def _run_opencv(self):
        cap = None
        try:
            if isinstance(self.source, str):
                cap = cv2.VideoCapture(self.source, cv2.CAP_FFMPEG, [
                    cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
                    cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000])
                if cap.isOpened():
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            else:
                backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF] if os.name == "nt" else [cv2.CAP_ANY]
                for backend in backends:
                    cap = cv2.VideoCapture(self.source, backend)
                    if cap.isOpened():
                        break
                    cap.release()
                if cap is not None and cap.isOpened():
                    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                    cap.set(cv2.CAP_PROP_FPS, 30)
            if cap is None or not cap.isOpened():
                raise RuntimeError("Nao foi possivel abrir a camera. Confira endereco, rede e permissoes.")
            previous = time.perf_counter()
            while not self.stop_event.is_set():
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError("A transmissao parou. Confira o Raspberry e reconecte.")
                previous = self._publish(frame, previous)
        finally:
            if cap is not None:
                cap.release()

    def _run(self):
        is_http = isinstance(self.source, str) and self.source.startswith(("http://", "https://"))
        while not self.stop_event.is_set():
            try:
                if is_http:
                    self._run_http_mjpeg()
                else:
                    self._run_opencv()
                if not self.reconnect:
                    return
            except Exception as exc:
                with self.lock:
                    self.error = str(exc)
                if not self.reconnect:
                    return
                self.stop_event.wait(1.0)
