"""Validação local: inferência real do best.pt e endpoints HTTP sem câmera física."""

import json
import os
from pathlib import Path
import sys
import threading
import time
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

from .iniciar_visao import READY_NN, ROOT, caminhos


def main():
    servidor, modelo = caminhos(READY_NN)
    sys.dont_write_bytecode = True
    os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".runtime/yolo"))
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    sys.path.insert(0, str(servidor.parent))
    import cv2
    from detector import annotate_image, infer, load_trained_model
    from servidor_visao import Saida, encode_jpeg, handler_for

    imagem = next((READY_NN / "train/3D shapes.v2i.yolov8/test/images").glob("*.jpg"))
    frame = cv2.imread(str(imagem))
    if frame is None:
        raise RuntimeError(f"Não foi possível ler {imagem}")
    deteccoes, timestamp, fps = infer(
        load_trained_model(modelo), frame, time.time(),
        SimpleNamespace(backend="treinado", conf=.35, imgsz=640), "cpu",
    )
    saida = Saida(modelo)
    jpeg = encode_jpeg(annotate_image(frame, deteccoes))
    saida.publicar(jpeg, timestamp, deteccoes, frame.shape[1], frame.shape[0], 1, fps)
    destino = ROOT / ".runtime"
    destino.mkdir(exist_ok=True)
    (destino / "best-validacao.jpg").write_bytes(jpeg)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(saida)) as http:
        http.daemon_threads = True
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        try:
            for rota in ("/saude", "/deteccoes"):
                cliente = HTTPConnection(*http.server_address, timeout=5)
                cliente.request("GET", rota)
                resposta = cliente.getresponse()
                dados = json.loads(resposta.read())
                assert resposta.status == 200 and dados["pronto"], dados
                assert dados["modelo"] == "best.pt"
                assert dados["deteccoes"] == deteccoes
                cliente.close()
            cliente = HTTPConnection(*http.server_address, timeout=5)
            cliente.request("GET", "/stream.mjpg?t=teste")
            resposta = cliente.getresponse()
            assert resposta.status == 200
            assert resposta.readline().strip() == b"--FRAME"
            assert b"image/jpeg" in resposta.readline()
            cliente.close()
        finally:
            http.shutdown()
            worker.join(timeout=5)
    (destino / "best-validacao.json").write_text(json.dumps(dados, indent=2), encoding="utf-8")
    print(json.dumps({"modelo": str(modelo), "imagem": str(imagem),
                      "deteccoes": deteccoes, "fps": round(fps, 2), "http": "ok"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
