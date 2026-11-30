"""Inicia o servidor HTTP do ready_nn com os pesos treinados do AGV."""

import argparse
import os
from pathlib import Path
import runpy
import sys

ROOT = Path(__file__).resolve().parents[1]
READY_NN = ROOT.parent / "ready_nn"


def caminhos(ready_nn):
    root = Path(ready_nn).resolve()
    servidor = root / "servidor_visao.py"
    modelo = root / "train/runs/shapes_yolo11n/weights/best.pt"
    for arquivo in (servidor, modelo):
        if not arquivo.is_file():
            raise FileNotFoundError(f"Arquivo necessário não encontrado: {arquivo}")
    return servidor, modelo


def main():
    cli = argparse.ArgumentParser(description=__doc__, add_help=False)
    cli.add_argument("--ready-nn", type=Path, default=READY_NN)
    args, extras = cli.parse_known_args()
    try:
        servidor, modelo = caminhos(args.ready_nn)
    except FileNotFoundError as exc:
        cli.error(str(exc))
    # Mantém caches e bytecode dentro do checkout de operação.
    sys.dont_write_bytecode = True
    os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".runtime/yolo"))
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    sys.path.insert(0, str(servidor.parent))
    if not any(arg == "--fonte" or arg.startswith("--fonte=") or arg == "--usb" or arg.startswith("--usb=") for arg in extras):
        extras = ["--fonte", "http://agilz.local:8000/stream.mjpg", *extras]
    sys.argv = [str(servidor), "--modelo", str(modelo), *extras]
    runpy.run_path(str(servidor), run_name="__main__")


if __name__ == "__main__":
    main()
