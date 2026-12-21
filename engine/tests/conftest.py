"""Shared pytest fixtures and test helpers for HA Vision Engine API tests."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from ha_vision_engine.contracts import (
    CameraConfig,
    FaceMatcher,
    FaceQuality,
    FaceShot,
    Match,
    VisionEngineProtocol,
    VisionEvents,
    VisionSettings,
)
from ha_vision_engine.main import create_app
from ha_vision_engine.vision.recognition.index import FaceIndex


def make_jpeg(
    width: int = 160,
    height: int = 160,
    color: tuple[int, int, int] = (40, 120, 200),
) -> bytes:
    """Create valid JPEG image bytes using OpenCV."""
    img = np.zeros((height, width, 3), dtype=np.uint8)
    img[:, :] = color
    cv2.rectangle(img, (20, 20), (width - 20, height - 20), (255, 255, 255), 2)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])
    assert ok
    return buf.tobytes()


def make_embedding(seed: int) -> NDArray[np.float32]:
    """Generate a deterministic L2-normalized float32[512] embedding."""
    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(512).astype(np.float32)
    norm = float(np.linalg.norm(vec))
    return (vec / norm).astype(np.float32)


def make_quality(
    *,
    passed: bool = True,
    reasons: tuple[str, ...] = (),
    sharpness: float = 120.0,
    size: int = 128,
    yaw: float = 0.05,
    pitch: float = 0.0,
    roll: float = 2.0,
    motion: float = 0.01,
    det_score: float = 0.95,
    score: float = 0.88,
) -> FaceQuality:
    """Build a ``FaceQuality`` instance for tests."""
    return FaceQuality(
        sharpness=sharpness,
        size=size,
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        motion=motion,
        det_score=det_score,
        score=score,
        passed=passed,
        reasons=reasons,
    )


def make_shot(
    *,
    camera_id: str = "laboratorio",
    ts: float | None = None,
    seed: int = 1,
    quality: FaceQuality | None = None,
    bbox: tuple[int, int, int, int] = (10, 10, 150, 150),
) -> FaceShot:
    """Build a ``FaceShot`` with real JPEG bytes and a deterministic embedding."""
    return FaceShot(
        camera_id=camera_id,
        ts=time.time() if ts is None else ts,
        crop_jpeg=make_jpeg(112, 112, (20, 80, 180)),
        snapshot_jpeg=make_jpeg(320, 240, (60, 60, 60)),
        embedding=make_embedding(seed),
        quality=quality or make_quality(),
        bbox=bbox,
    )


class FakeVisionEngine(VisionEngineProtocol):
    """Controllable fake VisionEngine for API, service, and WebSocket tests."""

    def __init__(
        self,
        settings: VisionSettings,
        events: VisionEvents,
        matcher: FaceMatcher,
    ) -> None:
        self.settings = settings
        self.events = events
        self.matcher = matcher
        self.cameras: list[CameraConfig] = []
        self.enabled_calls: list[tuple[str, bool]] = []
        self.clear_cooldown_calls: list[str | None] = []
        self.identify_calls: list[tuple[str, float]] = []
        self.stopped = False
        self.models_loaded = True
        self.device = "GPU.0"

        self.identify_handler: Callable[[str, float], list[tuple[FaceShot, Match]]] | None = None
        self.analyze_handler: Callable[[bytes], list[FaceShot]] | None = None
        self.latest_frames: dict[str, bytes] = {}
        self.latest_frame_handler: Callable[[str], bytes | None] | None = None

    def apply_cameras(self, cameras: list[CameraConfig]) -> None:
        self.cameras = list(cameras)

    def update_settings(self, settings: VisionSettings) -> None:
        self.settings = settings

    def set_enabled(self, camera_id: str, enabled: bool) -> None:
        self.enabled_calls.append((camera_id, enabled))

    def clear_cooldown(self, camera_id: str | None = None) -> None:
        self.clear_cooldown_calls.append(camera_id)

    def identify(
        self,
        camera_id: str,
        duration_s: float = 3.0,
    ) -> list[tuple[FaceShot, Match]]:
        self.identify_calls.append((camera_id, duration_s))
        if self.identify_handler is not None:
            return self.identify_handler(camera_id, duration_s)
        return []

    def analyze_image(self, jpeg: bytes) -> list[FaceShot]:
        if self.analyze_handler is not None:
            return self.analyze_handler(jpeg)
        return [make_shot(camera_id="upload", seed=42)]

    def get_latest_frame_jpeg(self, camera_id: str) -> bytes | None:
        if self.latest_frame_handler is not None:
            return self.latest_frame_handler(camera_id)
        return self.latest_frames.get(camera_id)

    def health(self) -> dict[str, Any]:
        return {
            "device": self.device,
            "models_loaded": self.models_loaded,
        }

    def stop(self) -> None:
        self.stopped = True


@pytest.fixture
def make_test_app(tmp_path: Path) -> Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]]:
    """Return a factory creating an isolated FastAPI app with fake engine and real FaceIndex."""

    def _build(
        *,
        data_dir: Path | None = None,
        api_key: str | None = None,
        retention_interval_s: float = 0.0,
    ) -> tuple[FastAPI, FakeVisionEngine, FaceIndex]:
        holder: dict[str, FakeVisionEngine] = {}
        index = FaceIndex(threshold=0.45)

        def _engine_factory(
            settings: VisionSettings,
            events: VisionEvents,
            matcher: FaceMatcher,
        ) -> FakeVisionEngine:
            fake = FakeVisionEngine(settings, events, matcher)
            holder["engine"] = fake
            return fake

        app = create_app(
            data_dir=data_dir or (tmp_path / "data"),
            api_key=api_key,
            retention_interval_s=retention_interval_s,
            engine_factory=_engine_factory,
            face_index=index,
        )
        return app, holder["engine"], index

    return _build


@pytest.fixture
def api_env(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
) -> tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI]:
    """Provide a running TestClient, FakeVisionEngine, FaceIndex, and FastAPI app."""
    app, engine, index = make_test_app()
    with TestClient(app) as client:
        yield client, engine, index, app
