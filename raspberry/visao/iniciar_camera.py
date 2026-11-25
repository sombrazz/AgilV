"""Execute no Pi para publicar a câmera CSI ou USB na porta 8000."""

from pathlib import Path
import runpy
import sys

if __name__ == "__main__":
    script = Path(__file__).resolve().parents[2] / "ready_nn/raspberry_stream.py"
    if not script.is_file():
        sys.exit(f"Copie ready_nn/raspberry_stream.py ao lado da pasta raspberry: {script}")
    sys.dont_write_bytecode = True
    sys.argv[0] = str(script)
    runpy.run_path(str(script), run_name="__main__")
