import argparse
import json
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

COLOR_REFS = {
    "red": 0,
    "brown": 16,
    "yellow": 30,
    "green": 60,
    "cyan": 90,
    "blue": 120,
    "purple": 150,
}

DRAW_BGR = {
    "red": (0, 0, 255),
    "brown": (19, 69, 139),
    "yellow": (0, 215, 255),
    "green": (0, 200, 0),
    "cyan": (255, 255, 0),
    "blue": (255, 0, 0),
    "purple": (255, 0, 255),
    "gray": (200, 200, 200),
}


def hue_distance(a, b):
    d = abs(a - b) % 180
    return min(d, 180 - d)


def mean_hue(hue, weight):
    ang = np.deg2rad(hue.astype(np.float32) * 2.0)
    w = weight.astype(np.float32)
    y = (np.sin(ang) * w).sum()
    x = (np.cos(ang) * w).sum()
    if x == 0 and y == 0:
        return 0.0
    return float(np.rad2deg(np.arctan2(y, x)) / 2.0) % 180.0


def classify_color(bgr_crop, sat_min=60, val_min=35, sat_frac_min=0.12):
    if bgr_crop.size == 0:
        return "unknown", 0.0
    hsv = cv2.cvtColor(bgr_crop, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    mask = (s >= sat_min) & (v >= val_min)
    frac = float(mask.mean())
    if frac < sat_frac_min:
        return "gray", 1.0 - frac
    hue = mean_hue(h[mask], s[mask])

    name = min(COLOR_REFS, key=lambda k: hue_distance(hue, COLOR_REFS[k]))
    confidence = min(1.0, frac / 0.5) * (1.0 - hue_distance(hue, COLOR_REFS[name]) / 90.0)
    return name, max(0.0, confidence)


def draw_detection(img, xyxy, label, color_bgr):
    x1, y1, x2, y2 = xyxy
    cv2.rectangle(img, (x1, y1), (x2, y2), color_bgr, 2)
    (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
    ty = max(y1, th + 6)
    cv2.rectangle(img, (x1, ty - th - 6), (x1 + tw + 6, ty + 2), color_bgr, -1)
    cv2.putText(
        img,
        label,
        (x1 + 3, ty - 4),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.5,
        (0, 0, 0),
        1,
        cv2.LINE_AA,
    )


def main():
    parser = argparse.ArgumentParser(description="YOLO shapes + HSV color")
    parser.add_argument(
        "--weights",
        default=str(Path(__file__).resolve().parent / "runs" / "shapes_yolo11n" / "weights" / "best.pt"),
    )
    parser.add_argument(
        "--source",
        default=str(Path(__file__).resolve().parent / "3D shapes.v2i.yolov8" / "test" / "images"),
    )
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent / "predicoes"),
    )
    parser.add_argument("--conf", type=float, default=0.35)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    model = YOLO(args.weights)
    results = model.predict(source=args.source, conf=args.conf, verbose=False)

    summary = []
    for r in results:
        img = r.orig_img.copy()
        path = Path(r.path)
        dets = []
        for box in r.boxes:
            x1, y1, x2, y2 = [int(v) for v in box.xyxy[0].tolist()]
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(img.shape[1], x2), min(img.shape[0], y2)
            crop = img[y1:y2, x1:x2]
            color, color_conf = classify_color(crop)
            shape = r.names[int(box.cls)]
            conf = float(box.conf)
            label = f"{color} {shape} {conf:.2f}"
            draw_detection(img, (x1, y1, x2, y2), label, DRAW_BGR.get(color, (255, 255, 255)))
            dets.append(
                {
                    "shape": shape,
                    "color": color,
                    "color_conf": round(color_conf, 3),
                    "conf": round(conf, 3),
                    "box": [x1, y1, x2, y2],
                }
            )
        cv2.imwrite(str(out_dir / path.name), img)
        summary.append({"file": path.name, "detections": dets})
        print(f"{path.name}: " + ", ".join(f"{d['color']} {d['shape']} ({d['conf']:.2f})" for d in dets))

    with open(out_dir / "predicoes.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)
    print(f"\nResultados salvos em {out_dir}")


if __name__ == "__main__":
    main()
