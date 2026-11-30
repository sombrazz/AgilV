from pathlib import Path
import shutil
import torch
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "cubes_unified" / "data.yaml"
RUN_NAME = "cubes_yolo11n"
DEPLOY_WEIGHTS = ROOT / "runs" / "shapes_yolo11n" / "weights" / "best.pt"
BACKUP_WEIGHTS = ROOT / "runs" / "shapes_yolo11n" / "weights" / "best_antigo_3dshapes.pt"


def main():
    use_gpu = torch.cuda.is_available()
    device = 0 if use_gpu else "cpu"
    batch = 32 if use_gpu else 16
    workers = 4
    print(f"Treinando YOLO11n | device={device} | gpu={torch.cuda.get_device_name(0) if use_gpu else 'CPU'}", flush=True)

    model = YOLO(str(ROOT / "yolo11n.pt"))
    model.train(
        data=str(DATA),
        epochs=80,
        imgsz=640,
        batch=batch,
        device=device,
        workers=workers,
        cache="ram",
        patience=25,
        seed=0,
        deterministic=True,
        cos_lr=True,
        close_mosaic=10,
        hsv_h=0.02,
        hsv_s=0.7,
        hsv_v=0.45,
        degrees=10.0,
        scale=0.55,
        plots=True,
        project=str(ROOT / "runs"),
        name=RUN_NAME,
        exist_ok=True,
    )

    best = ROOT / "runs" / RUN_NAME / "weights" / "best.pt"
    eval_model = YOLO(str(best))
    metrics_val = eval_model.val(data=str(DATA), split="val", device=device)
    metrics_test = eval_model.val(data=str(DATA), split="test", device=device)
    print(f"VAL  mAP50: {metrics_val.box.map50:.4f} | mAP50-95: {metrics_val.box.map:.4f} | P: {metrics_val.box.mp:.4f} | R: {metrics_val.box.mr:.4f}")
    print(f"TEST mAP50: {metrics_test.box.map50:.4f} | mAP50-95: {metrics_test.box.map:.4f} | P: {metrics_test.box.mp:.4f} | R: {metrics_test.box.mr:.4f}")

    if DEPLOY_WEIGHTS.is_file() and not BACKUP_WEIGHTS.is_file():
        shutil.copy2(DEPLOY_WEIGHTS, BACKUP_WEIGHTS)
        print(f"Backup do modelo antigo salvo em: {BACKUP_WEIGHTS}")
    DEPLOY_WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(best, DEPLOY_WEIGHTS)
    print(f"Novo modelo ativado em: {DEPLOY_WEIGHTS}")


if __name__ == "__main__":
    main()
