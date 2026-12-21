"""Integration-style unit tests for VisionEngine using fake backends and synthetic frames."""

from __future__ import annotations

import time

import pytest

from ha_vision_engine.contracts import (
    CameraConfig,
    FaceValidationError,
    VisionSettings,
    select_single_face,
)
from ha_vision_engine.vision.engine import VisionEngine
from ha_vision_engine.vision.geometry import decode_jpeg, encode_jpeg
from ha_vision_engine.vision.protocols import FaceDetection, PersonDetection
from ha_vision_engine.vision.recognition import FaceIndex
from tests.vision.fakes import (
    FakeFaceDetector,
    FakeFaceEmbedder,
    FakeFrameReaderFactory,
    FakePersonDetector,
    RecordingEvents,
    make_sharp_face_image,
    make_unit_embedding,
)


def _wait_until(predicate, timeout_s: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_engine_dual_stream_occupancy_and_best_shot_recognition() -> None:
    maxuel_emb = make_unit_embedding(77)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": [maxuel_emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    blur_img, _, _ = make_sharp_face_image(face_center=(160, 120), face_size=120, blur_ksize=21)

    person_det = FakePersonDetector(
        lambda frame, conf: [PersonDetection(bbox=(10, 10, 200, 220), confidence=0.91)]
    )
    face_det = FakeFaceDetector(
        lambda frame, thresh: [FaceDetection(bbox=bbox, score=0.95, landmarks=lm)]
    )
    face_emb = FakeFaceEmbedder(default_embedding=maxuel_emb)

    detect_url = "rtsp://10.0.0.10:554/sub"
    record_url = "rtsp://10.0.0.10:554/main"

    # Substream pushes 3 frames (min_frames_on=2 -> turns occupancy ON on frame 1)
    # Main stream pushes 2 warm-up frames (< 0.5s) then 4 sharp still frames (bracketed stillness)
    factory = FakeFrameReaderFactory(
        frames_by_url={
            detect_url: [(blur_img, 10.0), (sharp_img, 10.3), (sharp_img, 10.6)],
            record_url: [
                (blur_img, 10.3),
                (sharp_img, 10.5),
                (sharp_img, 10.9),
                (sharp_img, 11.1),
                (sharp_img, 11.3),
                (sharp_img, 11.5),
            ],
        }
    )
    events = RecordingEvents()
    settings = VisionSettings(best_shot_window_s=0.3, recognition_cooldown_s=30.0)
    engine = VisionEngine(
        settings=settings,
        events=events,
        matcher=index,
        person_detector=person_det,
        face_detector=face_det,
        face_embedder=face_emb,
        reader_factory=factory,
    )

    try:
        cam = CameraConfig(
            id="laboratorio",
            name="Laboratório",
            detect_url=detect_url,
            record_url=record_url,
            fps=3.0,
            face_fps=5.0,
            min_frames_on=2,
            off_delay_s=10.0,
        )
        engine.apply_cameras([cam])

        assert _wait_until(lambda: len(events.best_faces) >= 1, timeout_s=3.0)
        assert any(s.occupancy is True and s.person_count == 1 for s in events.states)
        assert len(events.person_detected) >= 1
        assert len(factory.readers_by_url.get(record_url, [])) == 1

        shot, match = events.best_faces[0]
        assert shot.camera_id == "laboratorio"
        assert shot.ts >= 10.9
        assert shot.quality.passed is True
        assert shot.crop_jpeg.startswith(b"\xff\xd8")
        assert shot.snapshot_jpeg.startswith(b"\xff\xd8")
        assert shot.embedding.shape == (512,)
        assert match.person_id == "maxuel"
        assert match.score == pytest.approx(1.0, abs=1e-4)

        health = engine.health()
        assert health["models_loaded"] is True
        assert health["cameras_count"] == 1
        assert health["cameras"]["laboratorio"]["status"] == "online"

        # Disabling camera stops streams, resets occupancy to OFF, and reports disabled
        engine.set_enabled("laboratorio", False)
        assert _wait_until(
            lambda: any(st.status == "disabled" for st in events.statuses), timeout_s=2.0
        )
        assert events.states[-1].occupancy is False
    finally:
        engine.stop()


def test_engine_identify_works_even_when_camera_is_disabled() -> None:
    debora_emb = make_unit_embedding(88)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"debora": [debora_emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    record_url = "rtsp://10.0.0.10:554/main_door"
    detect_url = "rtsp://10.0.0.10:554/sub_door"

    factory = FakeFrameReaderFactory(
        frames_by_url={
            record_url: [(sharp_img, 1.0), (sharp_img, 1.2)],
        }
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.15),
        events=events,
        matcher=index,
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(
            lambda frame, thresh: [FaceDetection(bbox=bbox, score=0.95, landmarks=lm)]
        ),
        face_embedder=FakeFaceEmbedder(default_embedding=debora_emb),
        reader_factory=factory,
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="entrada",
                    name="Entrada",
                    detect_url=detect_url,
                    record_url=record_url,
                    enabled=False,
                )
            ]
        )
        # No detect stream started since camera is disabled
        assert detect_url not in factory.readers_by_url

        # identify() burst-reads record_url even while camera is disabled
        results = engine.identify("entrada", duration_s=0.25)
        assert len(results) == 1
        shot, match = results[0]
        assert shot.camera_id == "entrada"
        assert shot.quality.passed is True
        assert match.person_id == "debora"
        assert match.score == pytest.approx(1.0, abs=1e-4)
        # Temporary reader was cleanly stopped
        assert factory.readers_by_url[record_url][0].stopped_count == 1
    finally:
        engine.stop()


def test_engine_analyze_image_static_quality_and_rejection_reasons() -> None:
    emb = make_unit_embedding(5)
    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    blur_img, _, _ = make_sharp_face_image(face_center=(160, 120), face_size=120, blur_ksize=21)

    current_detections: list[FaceDetection] = []
    face_emb = FakeFaceEmbedder(default_embedding=emb)
    engine = VisionEngine(
        settings=VisionSettings(),
        events=RecordingEvents(),
        matcher=FaceIndex(),
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(lambda frame, thresh: list(current_detections)),
        face_embedder=face_emb,
        reader_factory=FakeFrameReaderFactory(),
    )

    try:
        # 1. Valid sharp frontal face -> runs embed_face once
        current_detections[:] = [FaceDetection(bbox=bbox, score=0.94, landmarks=lm)]
        shots = engine.analyze_image(encode_jpeg(sharp_img))
        assert len(shots) == 1
        assert face_emb.calls == 1
        chosen = select_single_face(shots)
        assert chosen.quality.passed is True
        assert chosen.quality.motion == 0.0
        assert chosen.embedding.shape == (512,)

        # 2. Blurry photo -> reason == "blurry" AND skips heavy ArcFace embed_face!
        emb_calls_before = face_emb.calls
        shots_blur = engine.analyze_image(encode_jpeg(blur_img))
        assert len(shots_blur) == 1
        assert shots_blur[0].quality.passed is False
        assert face_emb.calls == emb_calls_before
        with pytest.raises(FaceValidationError) as exc_blur:
            select_single_face(shots_blur)
        assert exc_blur.value.reason == "blurry"

        # 3. No face -> reason == "no_face"
        current_detections.clear()
        shots_none = engine.analyze_image(encode_jpeg(sharp_img))
        assert shots_none == []
        with pytest.raises(FaceValidationError) as exc_none:
            select_single_face(shots_none)
        assert exc_none.value.reason == "no_face"

        # 4. Multiple faces -> reason == "multiple_faces"
        current_detections[:] = [
            FaceDetection(bbox=bbox, score=0.95, landmarks=lm),
            FaceDetection(bbox=bbox, score=0.91, landmarks=lm),
        ]
        shots_multi = engine.analyze_image(encode_jpeg(sharp_img))
        with pytest.raises(FaceValidationError) as exc_multi:
            select_single_face(shots_multi)
        assert exc_multi.value.reason == "multiple_faces"

        # 5. Corrupt image bytes -> FaceValidationError("invalid_image")
        with pytest.raises(FaceValidationError) as exc_invalid:
            engine.analyze_image(b"not-a-jpeg")
        assert exc_invalid.value.reason == "invalid_image"
    finally:
        engine.stop()


def test_engine_update_settings_propagates_recognition_threshold() -> None:
    index = FaceIndex(threshold=0.45)
    engine = VisionEngine(
        settings=VisionSettings(recognition_threshold=0.45),
        events=RecordingEvents(),
        matcher=index,
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(),
        face_embedder=FakeFaceEmbedder(),
        reader_factory=FakeFrameReaderFactory(),
    )
    try:
        engine.update_settings(VisionSettings(recognition_threshold=0.62))
        assert index.threshold == pytest.approx(0.62)
    finally:
        engine.stop()


def test_engine_serializes_inference_and_reconciles_cameras() -> None:
    import threading

    active_infer = 0
    max_concurrent = 0
    guard = threading.Lock()

    def slow_person_detect(frame, conf):
        nonlocal active_infer, max_concurrent
        with guard:
            active_infer += 1
            max_concurrent = max(max_concurrent, active_infer)
        time.sleep(0.02)
        with guard:
            active_infer -= 1
        return []

    img, _, _ = make_sharp_face_image()
    img2, _, _ = make_sharp_face_image(face_center=(120, 100), seed=99)
    url1 = "rtsp://10.0.0.10:554/cam1"
    url2 = "rtsp://10.0.0.10:554/cam2"
    factory = FakeFrameReaderFactory(
        frames_by_url={
            url1: [(img, 1.0), (img2, 1.3)],
            url2: [(img, 1.0), (img2, 1.3)],
        }
    )
    person_det = FakePersonDetector(slow_person_detect)
    engine = VisionEngine(
        settings=VisionSettings(),
        events=RecordingEvents(),
        matcher=FaceIndex(),
        person_detector=person_det,
        face_detector=FakeFaceDetector(),
        face_embedder=FakeFaceEmbedder(),
        reader_factory=factory,
    )

    try:
        cam1 = CameraConfig(id="cam1", name="Cam 1", detect_url=url1)
        cam2 = CameraConfig(id="cam2", name="Cam 2", detect_url=url2)
        engine.apply_cameras([cam1, cam2])

        assert _wait_until(lambda: person_det.calls >= 4, timeout_s=3.0)
        assert max_concurrent == 1

        # In-place threshold update does NOT recreate reader
        cam1_updated = CameraConfig(id="cam1", name="Cam 1", detect_url=url1, person_confidence=0.7)
        engine.apply_cameras([cam1_updated, cam2])
        assert len(factory.readers_by_url[url1]) == 1

        # Removing cam2 stops cam2's reader
        engine.apply_cameras([cam1_updated])
        assert factory.readers_by_url[url2][0].stopped_count == 1
        assert engine.health()["cameras_count"] == 1
    finally:
        engine.stop()


def test_engine_identify_waits_for_delayed_first_frame_before_burst_window() -> None:
    import threading

    emb = make_unit_embedding(55)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": [emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    record_url = "rtsp://10.0.0.10:554/slow_rtsp"
    factory = FakeFrameReaderFactory()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.15),
        events=RecordingEvents(),
        matcher=index,
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(
            lambda frame, thresh: [FaceDetection(bbox=bbox, score=0.95, landmarks=lm)]
        ),
        face_embedder=FakeFaceEmbedder(default_embedding=emb),
        reader_factory=factory,
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="cam_slow",
                    name="Slow RTSP",
                    detect_url=record_url,
                    enabled=False,
                )
            ]
        )

        # Push frames ONLY after 0.35s (> duration_s=0.20s) to simulate RTSP startup latency
        def delayed_feeder() -> None:
            time.sleep(0.35)
            reader = factory.readers_by_url[record_url][0]
            reader.push(sharp_img, ts=1.0)
            time.sleep(0.05)
            reader.push(sharp_img, ts=1.2)

        feeder = threading.Thread(target=delayed_feeder, daemon=True)
        feeder.start()

        results = engine.identify("cam_slow", duration_s=0.20, connect_timeout_s=2.0)
        feeder.join(timeout=1.0)

        assert len(results) == 1
        shot, match = results[0]
        assert shot.quality.passed is True
        assert match.person_id == "maxuel"
    finally:
        engine.stop()


def test_engine_missing_env_var_sets_camera_error_in_loop_and_identify(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ha_vision_engine.vision.stream import FFmpegFrameReaderFactory

    monkeypatch.delenv("HA_VISION_X", raising=False)
    placeholder_url = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_X}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(),
        events=events,
        matcher=FaceIndex(),
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(),
        face_embedder=FakeFaceEmbedder(),
        reader_factory=FFmpegFrameReaderFactory(timeout_s=1.0),
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="nvr_cam",
                    name="NVR Cam",
                    detect_url=placeholder_url,
                    enabled=True,
                ),
                CameraConfig(
                    id="nvr_cam_disabled",
                    name="NVR Cam Disabled",
                    detect_url=placeholder_url,
                    enabled=False,
                ),
            ]
        )

        assert _wait_until(
            lambda: any(
                st.camera_id == "nvr_cam"
                and st.status == "error"
                and st.error == "missing env HA_VISION_X"
                for st in events.statuses
            ),
            timeout_s=3.0,
        )
        health = engine.health()
        assert health["cameras"]["nvr_cam"] == {
            "status": "error",
            "error": "missing env HA_VISION_X",
        }

        # identify() handles missing env var gracefully without crashing or blocking
        start = time.monotonic()
        results = engine.identify("nvr_cam_disabled", duration_s=1.0, connect_timeout_s=5.0)
        elapsed = time.monotonic() - start
        assert results == []
        assert elapsed < 1.0
        assert any(
            st.camera_id == "nvr_cam_disabled"
            and st.status == "error"
            and st.error == "missing env HA_VISION_X"
            for st in events.statuses
        )
    finally:
        engine.stop()


def test_engine_get_latest_frame_jpeg_returns_jpeg_and_none_when_unavailable() -> None:
    sharp_img, _, _ = make_sharp_face_image(face_center=(160, 120), face_size=120)
    url_active = "rtsp://10.0.0.10:554/active_cam"
    url_empty = "rtsp://10.0.0.10:554/empty_cam"

    factory = FakeFrameReaderFactory(
        frames_by_url={
            url_active: [(sharp_img, 1.0)],
            url_empty: [],
        }
    )
    engine = VisionEngine(
        settings=VisionSettings(),
        events=RecordingEvents(),
        matcher=FaceIndex(),
        person_detector=FakePersonDetector(),
        face_detector=FakeFaceDetector(),
        face_embedder=FakeFaceEmbedder(),
        reader_factory=factory,
    )

    try:
        # Unknown camera -> None
        assert engine.get_latest_frame_jpeg("nonexistent") is None

        engine.apply_cameras(
            [
                CameraConfig(id="active_cam", name="Active", detect_url=url_active, enabled=True),
                CameraConfig(id="empty_cam", name="Empty", detect_url=url_empty, enabled=True),
            ]
        )

        # Camera with no frames decoded yet -> None
        assert engine.get_latest_frame_jpeg("empty_cam") is None

        # Active camera returns valid cached JPEG once a frame is received
        assert _wait_until(
            lambda: engine.get_latest_frame_jpeg("active_cam") is not None, timeout_s=2.0
        )
        jpeg1 = engine.get_latest_frame_jpeg("active_cam")
        assert jpeg1 is not None
        assert jpeg1.startswith(b"\xff\xd8")
        decoded = decode_jpeg(jpeg1)
        assert decoded is not None
        assert decoded.shape[:2] == sharp_img.shape[:2]

        # Repeated fetch within cache TTL returns the cached bytes object
        jpeg2 = engine.get_latest_frame_jpeg("active_cam")
        assert jpeg2 == jpeg1

        # Disabling camera clears cached live snapshot
        engine.set_enabled("active_cam", False)
        assert engine.get_latest_frame_jpeg("active_cam") is None
    finally:
        engine.stop()


def test_record_stream_warmup_skips_initial_frames() -> None:
    emb = make_unit_embedding(91)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"alice": [emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    detect_url = "rtsp://10.0.0.10:554/warmup_sub"
    record_url = "rtsp://10.0.0.10:554/warmup_main"

    # First 3 record frames are within 0.5s warmup (t=20.0, 20.2, 20.4) and MUST be skipped;
    # only frames at t >= 20.5 feed face detection!
    face_det = FakeFaceDetector(
        lambda frame, thresh: [FaceDetection(bbox=bbox, score=0.95, landmarks=lm)]
    )
    factory = FakeFrameReaderFactory(
        frames_by_url={
            detect_url: [(sharp_img, 20.0), (sharp_img, 20.1)],
            record_url: [
                (sharp_img, 20.0),
                (sharp_img, 20.2),
                (sharp_img, 20.4),
                (sharp_img, 20.6),
                (sharp_img, 20.8),
                (sharp_img, 21.0),
            ],
        }
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.3),
        events=events,
        matcher=index,
        person_detector=FakePersonDetector(
            lambda frame, conf: [PersonDetection(bbox=(10, 10, 200, 220), confidence=0.9)]
        ),
        face_detector=face_det,
        face_embedder=FakeFaceEmbedder(default_embedding=emb),
        reader_factory=factory,
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="cam_warmup",
                    name="Warmup",
                    detect_url=detect_url,
                    record_url=record_url,
                    min_frames_on=2,
                )
            ]
        )
        assert _wait_until(lambda: len(events.best_faces) >= 1, timeout_s=3.0)
        shot, match = events.best_faces[0]
        assert match.person_id == "alice"
        # Winner must be the middle post-warmup frame (20.8), never a warmup frame (< 20.5)
        assert shot.ts == pytest.approx(20.8)
        # Exactly the 3 post-warmup frames were passed to face_det (warmup frames skipped)
        assert face_det.calls == 3
    finally:
        engine.stop()


def test_camera_worker_throttles_4k_scrfd_when_all_tracks_recognized() -> None:
    emb = make_unit_embedding(42)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": [emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    detect_url = "rtsp://10.0.0.10:554/throttle_sub"
    record_url = "rtsp://10.0.0.10:554/throttle_main"

    face_det = FakeFaceDetector(
        lambda frame, thresh: [FaceDetection(bbox=bbox, score=0.95, landmarks=lm)]
    )
    # 2 warmup frames (<0.5s), 3 frames to recognize (10.6, 10.8, 11.0),
    # then 6 more 5Hz frames over 1.2s (11.2, 11.4, 11.6, 11.8, 12.0, 12.2):
    # frames 11.2..11.8 MUST be throttled, 12.0 runs (1.0s elapsed), 12.2 throttled!
    record_frames = [
        (sharp_img, 10.0),
        (sharp_img, 10.2),
        (sharp_img, 10.6),
        (sharp_img, 10.8),
        (sharp_img, 11.0),
        (sharp_img, 11.2),
        (sharp_img, 11.4),
        (sharp_img, 11.6),
        (sharp_img, 11.8),
        (sharp_img, 12.0),
        (sharp_img, 12.2),
    ]
    factory = FakeFrameReaderFactory(
        frames_by_url={
            detect_url: [(sharp_img, 10.0), (sharp_img, 10.2)],
            record_url: record_frames,
        }
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.3),
        events=events,
        matcher=index,
        person_detector=FakePersonDetector(
            lambda frame, conf: [PersonDetection(bbox=(10, 10, 200, 220), confidence=0.95)]
        ),
        face_detector=face_det,
        face_embedder=FakeFaceEmbedder(default_embedding=emb),
        reader_factory=factory,
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="lab_throttle",
                    name="Lab Throttle",
                    detect_url=detect_url,
                    record_url=record_url,
                    min_frames_on=2,
                )
            ]
        )
        assert _wait_until(lambda: len(events.best_faces) >= 1, timeout_s=3.0)
        # Wait until all record frames have been consumed
        rec_reader = factory.readers_by_url[record_url][0]
        assert _wait_until(lambda: rec_reader._queue.empty(), timeout_s=2.0)
        time.sleep(0.05)
        # 3 initial post-warmup frames + 1 throttled 1Hz tick at 12.0s = 4 calls (not 9!)
        assert face_det.calls == 4

        # When person_count increases (2nd person enters), full 5Hz resumes immediately!
        detect_reader = factory.readers_by_url[detect_url][0]
        person_count_box = [2]
        engine._workers["lab_throttle"]._inference.detect_persons = (
            lambda frame, conf: [
                PersonDetection(bbox=(10, 10, 200, 220), confidence=0.95)
                for _ in range(person_count_box[0])
            ]
        )
        detect_reader.push(sharp_img, ts=12.3)
        assert _wait_until(lambda: detect_reader._queue.empty(), timeout_s=2.0)
        time.sleep(0.05)
        # Push a record frame only 0.4s after 12.0 (would be throttled, except count increased!)
        rec_reader.push(sharp_img, ts=12.4)
        assert _wait_until(lambda: rec_reader._queue.empty(), timeout_s=2.0)
        time.sleep(0.05)
        assert face_det.calls == 5
    finally:
        engine.stop()


def test_camera_worker_resets_occupancy_and_stops_record_reader_on_offline() -> None:
    sharp_img, _, _ = make_sharp_face_image(face_center=(160, 120), face_size=120)
    detect_url = "rtsp://10.0.0.10:554/offline_sub"
    record_url = "rtsp://10.0.0.10:554/offline_main"

    factory = FakeFrameReaderFactory(
        frames_by_url={
            detect_url: [(sharp_img, 1.0), (sharp_img, 1.2)],
            record_url: [],
        }
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(),
        events=events,
        matcher=FaceIndex(),
        person_detector=FakePersonDetector(
            lambda frame, conf: [PersonDetection(bbox=(10, 10, 200, 220), confidence=0.9)]
        ),
        face_detector=FakeFaceDetector(),
        face_embedder=FakeFaceEmbedder(),
        reader_factory=factory,
    )

    try:
        engine.apply_cameras(
            [
                CameraConfig(
                    id="cam_off",
                    name="Cam Offline",
                    detect_url=detect_url,
                    record_url=record_url,
                    min_frames_on=2,
                )
            ]
        )
        assert _wait_until(
            lambda: len(factory.readers_by_url.get(record_url, [])) == 1,
            timeout_s=2.0,
        )
        worker = engine._workers["cam_off"]
        assert worker._occupancy.occupied is True
        rec_reader = factory.readers_by_url[record_url][0]
        assert rec_reader.stopped_count == 0

        # Simulate detect reader going offline
        detect_reader = factory.readers_by_url[detect_url][0]
        detect_reader.emit_status("offline", "connection reset")

        assert worker._occupancy.occupied is False
        assert rec_reader.stopped_count == 1
        assert worker._record_reader is None
    finally:
        engine.stop()


def test_encode_snapshot_jpeg_downscales_4k_to_1280px() -> None:
    import numpy as np

    from ha_vision_engine.vision.geometry import encode_snapshot_jpeg

    frame_4k = np.full((2160, 3840, 3), 120, dtype=np.uint8)
    jpeg = encode_snapshot_jpeg(frame_4k, quality=85)
    decoded = decode_jpeg(jpeg)
    assert decoded is not None
    assert decoded.shape[:2] == (720, 1280)

    # Smaller frames are preserved without upscaling
    frame_hd = np.full((480, 640, 3), 80, dtype=np.uint8)
    decoded_hd = decode_jpeg(encode_snapshot_jpeg(frame_hd, quality=85))
    assert decoded_hd is not None
    assert decoded_hd.shape[:2] == (480, 640)


def test_openvino_model_reports_actual_execution_devices(tmp_path) -> None:
    from ha_vision_engine.vision.backends.openvino_runtime import OpenVINOModel

    dummy_onnx = tmp_path / "dummy.onnx"
    dummy_onnx.write_bytes(b"fake-onnx")

    class FakeCompiled:
        outputs = [object()]

        def __init__(self, exec_devices) -> None:
            self._exec_devices = exec_devices

        def get_property(self, name: str):
            if name == "EXECUTION_DEVICES":
                return self._exec_devices
            raise KeyError(name)

        def create_infer_request(self):
            return object()

    class FakeCore:
        def __init__(self, exec_devices) -> None:
            self._exec_devices = exec_devices

        def read_model(self, path: str):
            return object()

        def compile_model(self, model, device: str):
            return FakeCompiled(self._exec_devices)

    m_gpu = OpenVINOModel(dummy_onnx, device="AUTO", core=FakeCore(["GPU.0"]))
    assert m_gpu.resolved_device == "GPU.0"

    m_cpu = OpenVINOModel(dummy_onnx, device="AUTO", core=FakeCore(["CPU"]))
    assert m_cpu.resolved_device == "CPU"

    m_multi = OpenVINOModel(dummy_onnx, device="AUTO", core=FakeCore(["GPU.0", "CPU"]))
    assert m_multi.resolved_device == "GPU.0,CPU"
