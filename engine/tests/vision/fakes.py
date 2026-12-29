"""Synthetic image helpers and fake vision backends for deterministic unit tests."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import CameraStatus, FaceShot, Match, VisionEvents
from ha_vision_engine.vision.geometry import l2_normalize
from ha_vision_engine.vision.protocols import (
    FaceDetection,
    FaceDetector,
    FaceEmbedder,
    FrameReader,
    FrameReaderFactory,
    PersonDetection,
    PersonDetector,
    StatusCallback,
)


def make_sharp_face_image(
    width: int = 320,
    height: int = 240,
    face_center: tuple[int, int] = (160, 120),
    face_size: int = 120,
    *,
    blur_ksize: int = 0,
    seed: int = 42,
) -> tuple[NDArray[np.uint8], tuple[int, int, int, int], NDArray[np.float32]]:
    """Generate a synthetic BGR image with crisp high-frequency face texture and 5 landmarks."""
    rng = np.random.default_rng(seed)
    img = np.full((height, width, 3), 90, dtype=np.uint8)
    cx, cy = face_center
    half = face_size // 2
    x1 = max(0, cx - half)
    y1 = max(0, cy - half)
    x2 = min(width, cx + half)
    y2 = min(height, cy + half)

    # High-frequency checkerboard + facial features inside the face box for strong sharpness
    patch_h = y2 - y1
    patch_w = x2 - x1
    yy, xx = np.mgrid[0:patch_h, 0:patch_w]
    checker = (((xx // 4) + (yy // 4)) % 2).astype(np.uint8) * 140 + 50
    noise = rng.integers(0, 35, size=(patch_h, patch_w), dtype=np.uint8)
    face_patch = np.clip(checker + noise, 0, 255).astype(np.uint8)
    img[y1:y2, x1:x2, 0] = face_patch
    img[y1:y2, x1:x2, 1] = np.clip(face_patch.astype(np.int32) + 15, 0, 255).astype(np.uint8)
    img[y1:y2, x1:x2, 2] = np.clip(face_patch.astype(np.int32) + 30, 0, 255).astype(np.uint8)

    # Draw crisp eyes, nose, mouth
    le = (int(x1 + 0.34 * patch_w), int(y1 + 0.38 * patch_h))
    re = (int(x1 + 0.66 * patch_w), int(y1 + 0.38 * patch_h))
    nose = (int(x1 + 0.50 * patch_w), int(y1 + 0.56 * patch_h))
    lm = (int(x1 + 0.37 * patch_w), int(y1 + 0.76 * patch_h))
    rm = (int(x1 + 0.63 * patch_w), int(y1 + 0.76 * patch_h))

    cv2.circle(img, le, max(2, face_size // 18), (15, 15, 15), -1)
    cv2.circle(img, re, max(2, face_size // 18), (15, 15, 15), -1)
    cv2.circle(img, nose, max(2, face_size // 22), (240, 240, 240), -1)
    cv2.line(img, lm, rm, (20, 20, 220), max(2, face_size // 24))

    if blur_ksize > 1:
        k = blur_ksize if blur_ksize % 2 == 1 else blur_ksize + 1
        img = cv2.GaussianBlur(img, (k, k), 0)

    landmarks = np.array([le, re, nose, lm, rm], dtype=np.float32)
    return img, (x1, y1, x2, y2), landmarks


def make_unit_embedding(seed: int, dim: int = 512) -> NDArray[np.float32]:
    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(dim).astype(np.float32)
    return l2_normalize(vec)


class FakePersonDetector(PersonDetector):
    """Configurable person detector for tests."""

    def __init__(
        self,
        fn: Callable[[NDArray[np.uint8], float], list[PersonDetection]] | None = None,
    ) -> None:
        self._fn = fn
        self.calls: int = 0
        self.resolved_device = "CPU"

    def detect(self, frame_bgr: NDArray[np.uint8], conf_threshold: float) -> list[PersonDetection]:
        self.calls += 1
        if self._fn is not None:
            return self._fn(frame_bgr, conf_threshold)
        return []


class FakeFaceDetector(FaceDetector):
    """Configurable face detector for tests."""

    def __init__(
        self,
        fn: Callable[[NDArray[np.uint8], float], list[FaceDetection]] | None = None,
    ) -> None:
        self._fn = fn
        self.calls: int = 0

    def detect(
        self,
        frame_bgr: NDArray[np.uint8],
        score_threshold: float = 0.25,
    ) -> list[FaceDetection]:
        self.calls += 1
        if self._fn is not None:
            return self._fn(frame_bgr, score_threshold)
        return []


class FakeFaceEmbedder(FaceEmbedder):
    """Returns a deterministic embedding (or custom function output)."""

    def __init__(
        self,
        fn: Callable[[NDArray[np.uint8]], NDArray[np.float32]] | None = None,
        default_embedding: NDArray[np.float32] | None = None,
    ) -> None:
        self._fn = fn
        self._default = (
            default_embedding if default_embedding is not None else make_unit_embedding(1)
        )
        self.calls: int = 0

    def embed(self, aligned_face_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        self.calls += 1
        if self._fn is not None:
            return l2_normalize(self._fn(aligned_face_bgr))
        return self._default.copy()


class FakeFrameReader(FrameReader):
    """In-memory frame reader pushing preloaded or dynamically pushed frames."""

    def __init__(
        self,
        url: str,
        fps: float,
        hwaccel: str = "none",
        on_status: StatusCallback | None = None,
        initial_frames: list[tuple[NDArray[np.uint8], float]] | None = None,
    ) -> None:
        self.url = url
        self.fps = fps
        self.hwaccel = hwaccel
        self._on_status = on_status
        self._queue: queue.Queue[tuple[NDArray[np.uint8], float]] = queue.Queue()
        for item in initial_frames or []:
            self._queue.put(item)
        self._running = False
        self.started_count = 0
        self.stopped_count = 0

    @property
    def is_running(self) -> bool:
        return self._running

    def push(self, frame: NDArray[np.uint8], ts: float | None = None) -> None:
        self._queue.put((frame, time.time() if ts is None else ts))

    def emit_status(self, status: CameraStatus, error: str | None = None) -> None:
        if self._on_status is not None:
            self._on_status(status, error)

    def start(self) -> None:
        self._running = True
        self.started_count += 1
        if self._on_status is not None:
            self._on_status("online", None)

    def read(self, timeout_s: float = 1.0) -> tuple[NDArray[np.uint8], float] | None:
        if not self._running:
            return None
        try:
            return self._queue.get(timeout=max(0.01, timeout_s))
        except queue.Empty:
            return None

    def stop(self) -> None:
        self._running = False
        self.stopped_count += 1


class FakeFrameReaderFactory(FrameReaderFactory):
    """Records created readers by URL and feeds pre-configured frames."""

    def __init__(
        self,
        frames_by_url: dict[str, list[tuple[NDArray[np.uint8], float]]] | None = None,
    ) -> None:
        self._frames_by_url = frames_by_url or {}
        self._lock = threading.Lock()
        self.readers_by_url: dict[str, list[FakeFrameReader]] = {}

    def create(
        self,
        url: str,
        fps: float,
        hwaccel: str = "none",
        on_status: StatusCallback | None = None,
    ) -> FakeFrameReader:
        initial = list(self._frames_by_url.get(url, []))
        reader = FakeFrameReader(
            url=url,
            fps=fps,
            hwaccel=hwaccel,
            on_status=on_status,
            initial_frames=initial,
        )
        with self._lock:
            self.readers_by_url.setdefault(url, []).append(reader)
        return reader


@dataclass
class RecordedState:
    camera_id: str
    occupancy: bool
    person_count: int
    ts: float


@dataclass
class RecordedPersonDetected:
    camera_id: str
    count: int
    snapshot_jpeg: bytes
    ts: float


@dataclass
class RecordedStatus:
    camera_id: str
    status: CameraStatus
    error: str | None


class RecordingEvents(VisionEvents):
    """Thread-safe event recorder for testing ``VisionEngine``."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.states: list[RecordedState] = []
        self.person_detected: list[RecordedPersonDetected] = []
        self.best_faces: list[tuple[FaceShot, Match]] = []
        self.attentions: list[tuple[str, Match, float]] = []
        self.statuses: list[RecordedStatus] = []

    def on_state(self, camera_id: str, occupancy: bool, person_count: int, ts: float) -> None:
        with self._lock:
            self.states.append(RecordedState(camera_id, occupancy, person_count, ts))

    def on_person_detected(
        self,
        camera_id: str,
        count: int,
        snapshot_jpeg: bytes,
        ts: float,
    ) -> None:
        with self._lock:
            self.person_detected.append(
                RecordedPersonDetected(camera_id, count, snapshot_jpeg, ts)
            )

    def on_best_face(self, shot: FaceShot, match: Match) -> None:
        with self._lock:
            self.best_faces.append((shot, match))

    def on_attention(self, camera_id: str, match: Match, ts: float) -> None:
        with self._lock:
            self.attentions.append((camera_id, match, ts))

    def on_camera_status(
        self,
        camera_id: str,
        status: CameraStatus,
        error: str | None = None,
    ) -> None:
        with self._lock:
            self.statuses.append(RecordedStatus(camera_id, status, error))
