"""Sustained gaze: tracker rules and camera worker behaviour."""

from __future__ import annotations

import time

import numpy as np
import pytest

from ha_vision_engine.contracts import CameraConfig, VisionSettings
from ha_vision_engine.vision.attention import AttentionTracker
from ha_vision_engine.vision.engine import VisionEngine
from ha_vision_engine.vision.protocols import FaceDetection, PersonDetection
from ha_vision_engine.vision.recognition import FaceIndex
from tests.conftest import make_quality
from tests.vision.fakes import (
    FakeFaceDetector,
    FakeFaceEmbedder,
    FakeFrameReaderFactory,
    FakePersonDetector,
    RecordingEvents,
    make_sharp_face_image,
    make_unit_embedding,
)

LOOKING = make_quality(yaw=0.05)
AWAY = make_quality(yaw=0.30)
# Measured in a real room: talking to someone, half turned and looking down.
HALF_TURNED = make_quality(yaw=0.1754, pitch=0.2153)


def feed(tracker: AttentionTracker, quality, start: float, end: float, step: float = 0.4):
    """Feed one face at a steady rate and return the instants it became due."""
    return [
        round(float(now), 1)
        for now in np.arange(start, end + 1e-6, step)
        if tracker.update([(1, quality)], float(now))
    ]


def test_gaze_must_be_held_and_is_reported_once_when_confirmed() -> None:
    tracker = AttentionTracker()
    assert feed(tracker, LOOKING, 0.0, 0.8) == []
    assert feed(tracker, LOOKING, 1.2, 1.2) == [1.2]
    tracker.confirm(1)
    assert feed(tracker, LOOKING, 1.6, 10.0) == []
    # Looking away re-arms it.
    assert feed(tracker, AWAY, 10.4, 11.6) == []
    assert feed(tracker, LOOKING, 12.0, 13.2) == [13.2]


def test_unconfirmed_gaze_is_offered_again_and_short_glances_do_not_add_up() -> None:
    tracker = AttentionTracker()
    assert feed(tracker, LOOKING, 0.0, 3.6) == [1.2, 2.4, 3.6]
    tracker.reset()
    for start in (10.0, 13.0, 16.0):
        assert feed(tracker, LOOKING, start, start + 0.8) == []


def test_blur_and_motion_do_not_break_the_gaze() -> None:
    tracker = AttentionTracker()
    assert feed(tracker, LOOKING, 0.0, 0.4) == []
    blurred = make_quality(passed=False, reasons=("blurry", "moving"))
    assert feed(tracker, blurred, 0.8, 1.2) == [1.2]


@pytest.mark.parametrize("reason", ["not_frontal", "too_small", "low_confidence"])
def test_unreliable_faces_are_ignored(reason: str) -> None:
    quality = make_quality(passed=False, reasons=(reason,))
    assert feed(AttentionTracker(), quality, 0.0, 5.0) == []


@pytest.mark.parametrize(
    "quality", [HALF_TURNED, make_quality(yaw=0.15), make_quality(yaw=0.05, pitch=0.20)]
)
def test_faces_turned_aside_or_down_are_not_looking(quality) -> None:
    assert feed(AttentionTracker(), quality, 0.0, 5.0) == []


def _wait_until(predicate, timeout_s: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


@pytest.mark.parametrize(
    ("attention", "known", "expected"), [(True, True, 1), (True, False, 0), (False, True, 0)]
)
def test_worker_reports_known_people_and_keeps_the_stream_open(
    attention: bool, known: bool, expected: int
) -> None:
    emb = make_unit_embedding(42)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": [emb if known else make_unit_embedding(7)]})
    img, bbox, landmarks = make_sharp_face_image()
    sub, main = "rtsp://192.0.2.1/sub", "rtsp://192.0.2.1/main"
    frames = [(img, 10.0 + 0.2 * n) for n in range(40)]
    factory = FakeFrameReaderFactory(
        frames_by_url={sub: [(img, 10.0), (img, 10.2)], main: frames}
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.3),
        events=events,
        matcher=index,
        person_detector=FakePersonDetector(
            lambda _frame, _conf: [PersonDetection(bbox=(10, 10, 200, 220), confidence=0.95)]
        ),
        face_detector=FakeFaceDetector(
            lambda _frame, _conf: [FaceDetection(bbox=bbox, score=0.95, landmarks=landmarks)]
        ),
        face_embedder=FakeFaceEmbedder(default_embedding=emb),
        reader_factory=factory,
    )
    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="lab", name="Lab", detect_url=sub, record_url=main, attention=attention
                )
            ]
        )
        assert _wait_until(lambda: factory.readers_by_url.get(main))
        reader = factory.readers_by_url[main][0]
        if attention:
            assert _wait_until(reader._queue.empty)
            time.sleep(0.05)
            assert reader.stopped_count == 0
        else:
            assert _wait_until(lambda: reader.stopped_count >= 1)
        assert len(events.attentions) == expected
        if expected:
            shot, match = events.attentions[0]
            assert (shot.camera_id, match.person_id) == ("lab", "maxuel")
            assert shot.bbox == bbox and shot.snapshot_jpeg
            assert 11.0 <= shot.ts <= 12.5
        # Toggling detection keeps the option.
        engine.set_enabled("lab", False)
        assert engine._cameras["lab"].attention is attention
    finally:
        engine.stop()
