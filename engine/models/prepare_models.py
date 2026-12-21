#!/usr/bin/env python3
"""Download InsightFace ONNX models and export YOLO11n ONNX for HA Vision Engine.

Designed for both local development and multi-stage Docker builds:
- Exports ``yolo11n.onnx`` (static 640x640, opset 17) via ``ultralytics``.
- Downloads and extracts InsightFace ``buffalo_l`` (``det_10g.onnx``, ``w600k_r50.onnx``)
  or ``buffalo_s`` (``det_500m.onnx``, ``w600k_mbf.onnx``) directly from official
  InsightFace GitHub releases without needing the ``insightface`` Python package.
"""

from __future__ import annotations

import argparse
import logging
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="[prepare_models] %(message)s")
logger = logging.getLogger("prepare_models")

INSIGHTFACE_PACKS: dict[str, dict[str, object]] = {
    "buffalo_l": {
        "url": "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip",
        "files": ("det_10g.onnx", "w600k_r50.onnx"),
    },
    "buffalo_s": {
        "url": "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_s.zip",
        "files": ("det_500m.onnx", "w600k_mbf.onnx"),
    },
}


def download_file(url: str, dest: Path) -> None:
    """Download ``url`` to ``dest`` using a streaming stdlib request."""
    logger.info("Downloading %s -> %s", url, dest)
    req = urllib.request.Request(url, headers={"User-Agent": "ha-vision-model-builder/1.0"})
    with urllib.request.urlopen(req, timeout=180) as response, dest.open("wb") as out:
        shutil.copyfileobj(response, out, length=1024 * 1024)


def prepare_insightface(output_dir: Path, pack: str, *, force: bool = False) -> list[Path]:
    """Download and extract required SCRFD + ArcFace ONNX files from InsightFace release zip."""
    if pack not in INSIGHTFACE_PACKS:
        raise ValueError(f"Unsupported pack '{pack}'. Choose one of: {sorted(INSIGHTFACE_PACKS)}")

    spec = INSIGHTFACE_PACKS[pack]
    url = str(spec["url"])
    wanted_files = tuple(str(f) for f in spec["files"])  # type: ignore[union-attr]
    targets = [output_dir / name for name in wanted_files]

    if not force and all(path.is_file() and path.stat().st_size > 0 for path in targets):
        logger.info("InsightFace %s models already present; skipping download.", pack)
        return targets

    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="ha-vision-insightface-") as tmp:
        zip_path = Path(tmp) / f"{pack}.zip"
        download_file(url, zip_path)
        extracted: set[str] = set()
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.namelist():
                base = Path(member).name
                if base not in wanted_files:
                    continue
                target = output_dir / base
                logger.info("Extracting %s -> %s", member, target)
                with zf.open(member, "r") as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)
                extracted.add(base)

        missing = [name for name in wanted_files if name not in extracted]
        if missing:
            raise RuntimeError(f"Expected files {missing} not found inside {pack}.zip")

    return targets


def prepare_yolo(
    output_dir: Path,
    *,
    model_name: str = "yolo11n.pt",
    imgsz: int = 640,
    opset: int = 17,
    force: bool = False,
) -> Path:
    """Export Ultralytics YOLO11n weights to static ONNX ``yolo11n.onnx``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(model_name).stem
    target = output_dir / f"{stem}.onnx"
    if not force and target.is_file() and target.stat().st_size > 0:
        logger.info("YOLO model %s already present; skipping export.", target)
        return target

    try:
        from ultralytics import YOLO  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "ultralytics is required to export YOLO11n ONNX. "
            "Install ultralytics in the builder stage or pass --skip-yolo."
        ) from exc

    with tempfile.TemporaryDirectory(prefix="ha-vision-yolo-") as tmp:
        prev_cwd = Path.cwd()
        try:
            os.chdir(tmp)
            logger.info(
                "Loading %s and exporting ONNX (imgsz=%d, opset=%d)", model_name, imgsz, opset
            )
            model = YOLO(model_name)
            exported_path = Path(
                model.export(
                    format="onnx",
                    imgsz=imgsz,
                    opset=opset,
                    dynamic=False,
                    simplify=False,
                )
            )
            if not exported_path.is_file():
                raise RuntimeError(f"YOLO export did not produce expected file: {exported_path}")
            shutil.copy2(exported_path, target)
            logger.info("Saved YOLO ONNX model -> %s (%d bytes)", target, target.stat().st_size)
        finally:
            os.chdir(prev_cwd)

    return target


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare ONNX models for HA Vision Engine.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("/app/models"),
        help="Directory where ONNX model files will be saved (default: /app/models).",
    )
    parser.add_argument(
        "--pack",
        choices=sorted(INSIGHTFACE_PACKS.keys()),
        default="buffalo_l",
        help="InsightFace model pack to download (default: buffalo_l).",
    )
    parser.add_argument(
        "--yolo-model",
        default="yolo11n.pt",
        help="Ultralytics YOLO weights name to export (default: yolo11n.pt).",
    )
    parser.add_argument(
        "--imgsz",
        type=int,
        default=640,
        help="YOLO ONNX input image size (default: 640).",
    )
    parser.add_argument("--skip-yolo", action="store_true", help="Skip YOLO11n ONNX export.")
    parser.add_argument(
        "--skip-insightface",
        action="store_true",
        help="Skip InsightFace ONNX download.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-export / re-download even if present.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.skip_insightface:
        prepare_insightface(args.output_dir, args.pack, force=args.force)
    if not args.skip_yolo:
        prepare_yolo(
            args.output_dir,
            model_name=args.yolo_model,
            imgsz=args.imgsz,
            force=args.force,
        )
    logger.info("All requested models are ready in %s", args.output_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
