"""Backend and reader protocols for the HA Vision computer-vision core."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import CameraStatus


@dataclass(frozen=True)
class PersonDetection:
    """Single detected person bounding box in image pixel coordinates."""

    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    confidence: float


@dataclass(frozen=True)
class FaceDetection:
    """Single detected face bounding box and 5 facial landmarks in image pixels.

    Landmarks order follows SCRFD / ArcFace convention:
    ``[left_eye, right_eye, nose, left_mouth, right_mouth]`` with shape ``(5, 2)``.
    """

    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2)
    score: float
    landmarks: NDArray[np.float32]  # shape (5, 2)


@runtime_checkable
class PersonDetector(Protocol):
    """Detects persons in a BGR uint8 frame."""

    def detect(
        self,
        frame_bgr: NDArray[np.uint8],
        conf_threshold: float,
    ) -> list[PersonDetection]: ...


@runtime_checkable
class FaceDetector(Protocol):
    """Detects faces and 5-point landmarks in a BGR uint8 frame."""

    def detect(
        self,
        frame_bgr: NDArray[np.uint8],
        score_threshold: float = 0.25,
    ) -> list[FaceDetection]: ...


@runtime_checkable
class FaceEmbedder(Protocol):
    """Extracts a 512-D L2-normalized float32 embedding from a 112x112 aligned BGR face."""

    def embed(self, aligned_face_bgr: NDArray[np.uint8]) -> NDArray[np.float32]: ...


class StatusCallback(Protocol):
    """Callback notified when a stream reader changes connection state."""

    def __call__(self, status: CameraStatus, error: str | None = None) -> None: ...


@runtime_checkable
class FrameReader(Protocol):
    """Asynchronous latest-frame reader for a video/RTSP stream."""

    def start(self) -> None: ...

    def read(self, timeout_s: float = 1.0) -> tuple[NDArray[np.uint8], float] | None: ...

    def stop(self) -> None: ...

    @property
    def is_running(self) -> bool: ...


@runtime_checkable
class FrameReaderFactory(Protocol):
    """Factory creating ``FrameReader`` instances for a given URL and capture settings."""

    def create(
        self,
        url: str,
        fps: float,
        hwaccel: str = "none",
        on_status: StatusCallback | None = None,
    ) -> FrameReader: ...
