"""ArcFace ONNX face embedder (w600k_r50 / w600k_mbf) on OpenVINO Runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.vision.backends.openvino_runtime import OpenVINOModel
from ha_vision_engine.vision.geometry import l2_normalize
from ha_vision_engine.vision.protocols import FaceEmbedder


def preprocess_arcface(aligned_face_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
    """Convert an aligned BGR face to ``(1, 3, 112, 112)`` RGB normalized to ``[-1, 1]``."""
    if aligned_face_bgr.shape[:2] != (112, 112):
        resized = cv2.resize(aligned_face_bgr, (112, 112), interpolation=cv2.INTER_LINEAR)
    else:
        resized = aligned_face_bgr
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    tensor = (rgb.astype(np.float32) - 127.5) / 127.5
    tensor = np.transpose(tensor, (2, 0, 1))[np.newaxis, ...]
    return np.ascontiguousarray(tensor, dtype=np.float32)


class OpenVINOArcFaceEmbedder(FaceEmbedder):
    """OpenVINO Runtime implementation of ``FaceEmbedder`` producing float32[512] embeddings."""

    def __init__(
        self,
        model_path: Path,
        *,
        device: str = "AUTO",
        core: Any | None = None,
    ) -> None:
        self._model = OpenVINOModel(
            model_path,
            device=device,
            fixed_input_shape=(1, 3, 112, 112),
            core=core,
        )

    @property
    def resolved_device(self) -> str:
        return self._model.resolved_device

    def embed(self, aligned_face_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        tensor = preprocess_arcface(aligned_face_bgr)
        outputs = self._model.infer(tensor)
        if not outputs:
            return np.zeros(512, dtype=np.float32)
        return l2_normalize(outputs[0].reshape(-1))
