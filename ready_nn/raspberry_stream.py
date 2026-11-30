"""Run on Raspberry Pi OS: python3 raspberry_stream.py [--usb 0]."""
import argparse
import io
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Frames(io.BufferedIOBase):
    def __init__(self):
        super().__init__()
        self.condition = threading.Condition()
        self.frame = None
        self.sequence = 0

    def write(self, data):
        with self.condition:
            self.frame = bytes(data)
            self.sequence += 1
            self.condition.notify_all()
        return len(data)


def handler_for(output):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                page = b'<html><body><h2>Camera AGV</h2><img src="/stream.mjpg"></body></html>'
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                return
            if self.path != "/stream.mjpg":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=FRAME")
            self.end_headers()
            sequence = -1
            try:
                while True:
                    with output.condition:
                        ready = output.condition.wait_for(
                            lambda: output.frame is not None and output.sequence != sequence, timeout=10)
                        if not ready:
                            return
                        frame, sequence = output.frame, output.sequence
                    self.wfile.write(b"--FRAME\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                pass

        def log_message(self, *args):
            pass
    return Handler


class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=int, default=15)
    parser.add_argument("--rotacao", type=int, choices=(0, 180), default=180,
                        help="Rotacao da imagem em graus (padrao: 180 para camera invertida)")
    parser.add_argument("--usb", type=int, help="Indice de uma webcam USB; padrao: camera CSI")
    args = parser.parse_args()
    if min(args.width, args.height, args.fps) <= 0 or not 1 <= args.port <= 65535:
        parser.error("Resolucao, FPS e porta invalidos.")
    virar_180 = args.rotacao == 180
    output = Frames()
    camera = None
    stop = threading.Event()
    server = ReusableHTTPServer(("0.0.0.0", args.port), handler_for(output))
    server.daemon_threads = True
    producer = None
    recording = False
    try:
        if args.usb is None:
            from libcamera import Transform
            from picamera2 import Picamera2
            from picamera2.encoders import JpegEncoder
            from picamera2.outputs import FileOutput
            camera = Picamera2()
            camera.configure(camera.create_video_configuration(
                main={"size": (args.width, args.height)},
                controls={"FrameRate": args.fps},
                transform=Transform(hflip=virar_180, vflip=virar_180),
            ))
            camera.start_recording(JpegEncoder(), FileOutput(output))
            recording = True
        else:
            import cv2
            camera = cv2.VideoCapture(args.usb)
            camera.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
            camera.set(cv2.CAP_PROP_FPS, args.fps)
            if not camera.isOpened():
                raise RuntimeError("Webcam USB indisponivel.")

            def capture():
                while not stop.is_set():
                    ok, frame = camera.read()
                    if not ok:
                        print("Webcam parou de enviar imagens.", flush=True)
                        return
                    if virar_180:
                        frame = cv2.rotate(frame, cv2.ROTATE_180)
                    ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    if ok:
                        output.write(jpeg.tobytes())
                    stop.wait(1 / args.fps)
            producer = threading.Thread(target=capture, daemon=True)
            producer.start()
        print(f"Stream ativo na porta {args.port}: http://IP_DO_RASPBERRY:{args.port}/stream.mjpg", flush=True)
        print("Veja o IP com: hostname -I | Ctrl+C para parar", flush=True)
        server.serve_forever(poll_interval=.2)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()
        if producer:
            producer.join(timeout=2)
        if camera is not None:
            if args.usb is None:
                if recording:
                    camera.stop_recording()
                camera.close()
            else:
                camera.release()


if __name__ == "__main__":
    main()
