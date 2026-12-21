"""OpenVINO inference backend bundle for person detection, face detection, and embeddings."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ha_vision_engine.vision.backends.arcface_embedder import OpenVINOArcFaceEmbedder
from ha_vision_engine.vision.backends.openvino_runtime import ModelPaths, resolve_model_paths
from ha_vision_engine.vision.backends.scrfd_face import OpenVINOScrfdFaceDetector
from ha_vision_engine.vision.backends.yolo_person import OpenVINOYoloPersonDetector


@dataclass(frozen=True)
class OpenVINOBackends:
    """Loaded OpenVINO backends and resolved device metadata."""

    person_detector: OpenVINOYoloPersonDetector
    face_detector: OpenVINOScrfdFaceDetector
    face_embedder: OpenVINOArcFaceEmbedder
    resolved_device: str
    model_paths: ModelPaths


def load_openvino_backends(
    device: str = "AUTO",
    models_dir: str | Path | None = None,
) -> OpenVINOBackends:
    """Load YOLO11n, SCRFD, and ArcFace ONNX models using a shared OpenVINO Core."""
    import cv2
    import openvino as ov

    cv2.setNumThreads(1)
    paths = resolve_model_paths(models_dir)
    core = ov.Core()
    person_det = OpenVINOYoloPersonDetector(paths.person_model, device=device, core=core)
    face_det = OpenVINOScrfdFaceDetector(paths.face_det_model, device=device, core=core)
    face_emb = OpenVINOArcFaceEmbedder(paths.face_rec_model, device=device, core=core)
    return OpenVINOBackends(
        person_detector=person_det,
        face_detector=face_det,
        face_embedder=face_emb,
        resolved_device=person_det.resolved_device,
        model_paths=paths,
    )


__all__ = [
    "ModelPaths",
    "OpenVINOArcFaceEmbedder",
    "OpenVINOBackends",
    "OpenVINOScrfdFaceDetector",
    "OpenVINOYoloPersonDetector",
    "load_openvino_backends",
    "resolve_model_paths",
]
