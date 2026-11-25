from pathlib import Path

from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "3D shapes.v2i.yolov8" / "data.yaml"


def main():
    model = YOLO("yolo11n.pt")
    model.train(
        data=str(DATA),
        epochs=60,
        imgsz=640,
        batch=16,
        device="cpu",
        workers=4,
        cache="ram",
        patience=20,
        seed=0,
        deterministic=True,
        cos_lr=True,
        close_mosaic=10,
        plots=True,
        project=str(ROOT / "runs"),
        name="shapes_yolo11n",
        exist_ok=True,
    )

    metrics = model.val()
    print(f"mAP50: {metrics.box.map50:.4f}")
    print(f"mAP50-95: {metrics.box.map:.4f}")

    best = ROOT / "runs" / "shapes_yolo11n" / "weights" / "best.pt"
    print(f"BEST: {best}")


if __name__ == "__main__":
    main()
