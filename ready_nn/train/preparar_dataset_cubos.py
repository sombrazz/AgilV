"""Unifica os datasets de cubos (Roboflow + 3D shapes) em um dataset de classe unica `cube`."""

from __future__ import annotations

from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
OUT = ROOT / "cubes_unified"

ZIP_SOURCES = [
    ("ccl", REPO / "raspberry" / "Cube Colour Labeling.v4i.yolov11.zip", None),
    ("fri", REPO / "raspberry" / "dataset_friday.zip", None),
]
DIR_SOURCES = [
    # Em 3D shapes.v2i.yolov8: 0=ball, 1=cube, 2=cylinder.
    # Mantemos apenas classe 1 (cube -> 0); imagens so de ball/cylinder viram negativos (label vazio).
    ("s3d", ROOT / "3D shapes.v2i.yolov8", {1}),
]


def _clamp(v: float) -> float:
    return max(0.0, min(1.0, v))


def convert_label_text(text: str, keep_classes: set[int] | None) -> tuple[str, int, int]:
    """Converte linhas YOLO (bbox ou poligono) para classe unica 0 (cube)."""
    out_lines: list[str] = []
    boxes = 0
    poly_converted = 0
    for raw in text.splitlines():
        parts = raw.strip().split()
        if len(parts) < 5:
            continue
        try:
            cls_id = int(float(parts[0]))
            vals = [float(x) for x in parts[1:]]
        except ValueError:
            continue
        if keep_classes is not None and cls_id not in keep_classes:
            continue

        if len(vals) == 4:
            cx, cy, w, h = vals
            x1 = _clamp(cx - w / 2.0)
            y1 = _clamp(cy - h / 2.0)
            x2 = _clamp(cx + w / 2.0)
            y2 = _clamp(cy + h / 2.0)
        elif len(vals) >= 6 and len(vals) % 2 == 0:
            xs = [_clamp(x) for x in vals[0::2]]
            ys = [_clamp(y) for y in vals[1::2]]
            x1, x2 = min(xs), max(xs)
            y1, y2 = min(ys), max(ys)
            poly_converted += 1
        else:
            continue

        bw = x2 - x1
        bh = y2 - y1
        if bw <= 1e-4 or bh <= 1e-4:
            continue
        bcx = (x1 + x2) / 2.0
        bcy = (y1 + y2) / 2.0
        out_lines.append(f"0 {bcx:.6f} {bcy:.6f} {bw:.6f} {bh:.6f}")
        boxes += 1
    return ("\n".join(out_lines) + ("\n" if out_lines else "")), boxes, poly_converted


def ensure_dirs():
    if OUT.exists():
        shutil.rmtree(OUT)
    for split in ("train", "valid", "test"):
        (OUT / split / "images").mkdir(parents=True, exist_ok=True)
        (OUT / split / "labels").mkdir(parents=True, exist_ok=True)


def normalize_split(name: str) -> str | None:
    low = name.lower()
    if low == "train":
        return "train"
    if low in ("valid", "val"):
        return "valid"
    if low == "test":
        return "test"
    return None


def import_zip(prefix: str, zip_path: Path, keep_classes: set[int] | None) -> dict[str, int]:
    stats = {"train": 0, "valid": 0, "test": 0, "boxes": 0, "poly": 0, "neg": 0}
    if not zip_path.is_file():
        raise FileNotFoundError(f"Zip nao encontrado: {zip_path}")
    with zipfile.ZipFile(zip_path) as zf:
        # Map labels by (split, stem)
        label_map: dict[tuple[str, str], str] = {}
        image_entries: list[tuple[str, str, str]] = []
        for entry in zf.namelist():
            if entry.endswith("/"):
                continue
            parts = entry.replace("\\", "/").split("/")
            if len(parts) < 3:
                continue
            # Find split/images/... or split/labels/...
            for i in range(len(parts) - 2):
                sp = normalize_split(parts[i])
                kind = parts[i + 1].lower()
                if sp and kind in ("images", "labels"):
                    fname = parts[-1]
                    stem = Path(fname).stem
                    if kind == "labels" and fname.lower().endswith(".txt"):
                        label_map[(sp, stem)] = entry
                    elif kind == "images" and Path(fname).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                        image_entries.append((sp, fname, entry))
                    break

        seen: set[tuple[str, str]] = set()
        for sp, fname, entry in image_entries:
            key = (sp, fname)
            if key in seen:
                continue
            seen.add(key)
            stem = Path(fname).stem
            out_stem = f"{prefix}_{stem}"
            out_img = OUT / sp / "images" / f"{out_stem}{Path(fname).suffix.lower()}"
            out_lbl = OUT / sp / "labels" / f"{out_stem}.txt"

            out_img.write_bytes(zf.read(entry))
            lbl_entry = label_map.get((sp, stem))
            raw_txt = zf.read(lbl_entry).decode("utf-8", errors="replace") if lbl_entry else ""
            converted, n_boxes, n_poly = convert_label_text(raw_txt, keep_classes)
            out_lbl.write_text(converted, encoding="utf-8")

            stats[sp] += 1
            stats["boxes"] += n_boxes
            stats["poly"] += n_poly
            if n_boxes == 0:
                stats["neg"] += 1
    return stats


def import_dir(prefix: str, src_dir: Path, keep_classes: set[int] | None) -> dict[str, int]:
    stats = {"train": 0, "valid": 0, "test": 0, "boxes": 0, "poly": 0, "neg": 0}
    if not src_dir.is_dir():
        return stats
    for split in ("train", "valid", "test"):
        img_dir = src_dir / split / "images"
        lbl_dir = src_dir / split / "labels"
        if not img_dir.is_dir():
            continue
        for img_path in sorted(img_dir.iterdir()):
            if not img_path.is_file() or img_path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
                continue
            out_stem = f"{prefix}_{img_path.stem}"
            out_img = OUT / split / "images" / f"{out_stem}{img_path.suffix.lower()}"
            out_lbl = OUT / split / "labels" / f"{out_stem}.txt"
            shutil.copy2(img_path, out_img)
            lbl_path = lbl_dir / f"{img_path.stem}.txt"
            raw_txt = lbl_path.read_text(encoding="utf-8", errors="replace") if lbl_path.is_file() else ""
            converted, n_boxes, n_poly = convert_label_text(raw_txt, keep_classes)
            out_lbl.write_text(converted, encoding="utf-8")

            stats[split] += 1
            stats["boxes"] += n_boxes
            stats["poly"] += n_poly
            if n_boxes == 0:
                stats["neg"] += 1
    return stats


def main():
    ensure_dirs()
    totals = {"train": 0, "valid": 0, "test": 0, "boxes": 0, "poly": 0, "neg": 0}
    for prefix, zp, keep in ZIP_SOURCES:
        st = import_zip(prefix, zp, keep)
        print(f"[{prefix}] {zp.name}: {st}")
        for k in totals:
            totals[k] += st[k]
    for prefix, dp, keep in DIR_SOURCES:
        st = import_dir(prefix, dp, keep)
        print(f"[{prefix}] {dp.name}: {st}")
        for k in totals:
            totals[k] += st[k]

    data_yaml = OUT / "data.yaml"
    data_yaml.write_text(
        f"path: {OUT.as_posix()}\n"
        "train: train/images\n"
        "val: valid/images\n"
        "test: test/images\n\n"
        "nc: 1\n"
        "names: ['cube']\n",
        encoding="utf-8",
    )
    print(f"TOTAL UNIFICADO: {totals}")
    print(f"YAML: {data_yaml}")


if __name__ == "__main__":
    main()
