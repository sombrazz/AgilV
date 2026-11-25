"""Adapter for Roboflow hosted inference, with header authentication."""
import os
from pathlib import Path


def load_client(confidence):
    from inference_sdk import InferenceHTTPClient, InferenceConfiguration

    key = os.environ.get("ROBOFLOW_API_KEY", "").strip()
    if not key:
        config = Path(__file__).resolve().parent / ".env"
        if config.exists():
            for line in config.read_text(encoding="utf-8").splitlines():
                if line.startswith("ROBOFLOW_API_KEY="):
                    key = line.partition("=")[2].strip().strip('"').strip("'")
    if not key:
        raise RuntimeError("Defina ROBOFLOW_API_KEY no ambiente ou no arquivo .env.")
    return InferenceHTTPClient(
        api_url="https://serverless.roboflow.com", api_key=key,
    ).configure(InferenceConfiguration(
        api_key_transport="header", confidence_threshold=confidence,
    ))


def parse_predictions(result, width, height):
    aliases = {
        "cube": "cubo", "pyramid": "piramide", "cylinder": "cilindro",
        "sphere": "esfera", "ball": "esfera", "cone": "cone", "cuboid": "paralelepipedo",
        "rectangular prism": "paralelepipedo", "rectangular_prism": "paralelepipedo",
    }
    detections = []
    for pred in result.get("predictions", []):
        cx, cy = float(pred["x"]), float(pred["y"])
        w, h = float(pred["width"]), float(pred["height"])
        label = str(pred["class"])
        box = [max(0, int(cx-w/2)), max(0, int(cy-h/2)),
               min(width, int(cx+w/2)), min(height, int(cy+h/2))]
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        detections.append({"forma": aliases.get(label.lower(), label),
                           "classe_original": label, "confianca": float(pred["confidence"]),
                           "bbox": box, "origem": "roboflow"})
    return detections
