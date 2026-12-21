"""Unit tests for OpenVINO GPU/FP16 selection, FFmpeg thread caps, and 4K on-demand bursts."""

from __future__ import annotations

import time
from pathlib import Path

from ha_vision_engine.contracts import CameraConfig, VisionSettings
from ha_vision_engine.vision.backends.openvino_runtime import (
    build_compile_config,
    resolve_cache_dir,
    select_target_device,
)
from ha_vision_engine.vision.camera_worker import RecordBurstController
from ha_vision_engine.vision.engine import VisionEngine
from ha_vision_engine.vision.protocols import FaceDetection, PersonDetection
from ha_vision_engine.vision.recognition import FaceIndex
from ha_vision_engine.vision.stream import build_ffmpeg_cmd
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


def test_select_target_device_prefers_direct_gpu_over_auto() -> None:
    assert select_target_device("AUTO", ["CPU", "GPU"]) == "GPU"
    assert select_target_device("auto", ["CPU", "GPU.0"]) == "GPU"
    assert select_target_device("AUTO", ["CPU"]) == "CPU"
    assert select_target_device("CPU", ["CPU", "GPU"]) == "CPU"
    assert select_target_device("GPU", ["CPU", "GPU"]) == "GPU"


def test_build_compile_config_for_gpu_and_cpu(tmp_path: Path) -> None:
    cache_dir = tmp_path / "ov_cache"
    gpu_cfg = build_compile_config("GPU", cache_dir=cache_dir)
    assert gpu_cfg["PERFORMANCE_HINT"] == "LATENCY"
    assert gpu_cfg["NUM_STREAMS"] == "1"
    assert gpu_cfg["INFERENCE_PRECISION_HINT"] == "f16"
    assert gpu_cfg["CACHE_DIR"] == str(cache_dir)
    assert "INFERENCE_NUM_THREADS" not in gpu_cfg

    cpu_cfg = build_compile_config("CPU", cache_dir=cache_dir, cpu_count=12)
    assert cpu_cfg["PERFORMANCE_HINT"] == "LATENCY"
    assert cpu_cfg["NUM_STREAMS"] == "1"
    assert cpu_cfg["INFERENCE_NUM_THREADS"] == "4"
    assert "INFERENCE_PRECISION_HINT" not in cpu_cfg


def test_resolve_cache_dir_respects_env(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HA_VISION_OV_CACHE_DIR", "none")
    assert resolve_cache_dir() is None

    custom_cache = tmp_path / "custom_ov"
    monkeypatch.setenv("HA_VISION_OV_CACHE_DIR", str(custom_cache))
    resolved = resolve_cache_dir()
    assert resolved == custom_cache
    assert custom_cache.is_dir()

    monkeypatch.delenv("HA_VISION_OV_CACHE_DIR", raising=False)
    monkeypatch.setenv("HA_VISION_DATA_DIR", str(tmp_path))
    default_resolved = resolve_cache_dir()
    assert default_resolved == tmp_path / "ov_cache"
    assert default_resolved.is_dir()


def test_build_ffmpeg_cmd_caps_filter_threads() -> None:
    cmd = build_ffmpeg_cmd("rtsp://10.0.0.10:554/sub", fps=3.0, hwaccel="vaapi")
    assert cmd[cmd.index("-filter_threads") + 1] == "1"
    assert cmd[cmd.index("-filter_complex_threads") + 1] == "1"
    assert cmd[cmd.index("-threads") + 1] == "1"


def test_record_burst_controller_lifecycle() -> None:
    ctrl = RecordBurstController(
        burst_max_s=20.0,
        recognized_grace_s=2.0,
        recheck_interval_s=60.0,
    )
    # 1. Occupancy turns ON -> burst starts
    assert ctrl.on_occupancy(occupied=True, person_count=1, turned_on=True, now=100.0) is True
    assert ctrl.active is True

    # 2. All tracks recognized at t=103.0 -> stays open during 2s grace, closes at t=105.0
    assert ctrl.should_close_burst(all_tracks_recognized=True, now=103.0) is False
    assert ctrl.should_close_burst(all_tracks_recognized=True, now=104.5) is False
    assert ctrl.should_close_burst(all_tracks_recognized=True, now=105.0) is True
    assert ctrl.active is False
    assert ctrl.session_recognized is True

    # 3. Stays closed even after 120s while same person remains in room
    assert ctrl.on_occupancy(occupied=True, person_count=1, turned_on=False, now=225.0) is False

    # 4. Second person enters (person_count increases 1 -> 2) -> burst re-opens immediately!
    assert ctrl.on_occupancy(occupied=True, person_count=2, turned_on=False, now=230.0) is True
    assert ctrl.active is True

    # 5. Reset & test max-burst timeout + periodic recheck when nobody looks at camera
    ctrl.reset()
    assert ctrl.on_occupancy(occupied=True, person_count=1, turned_on=True, now=300.0) is True
    assert ctrl.should_close_burst(all_tracks_recognized=False, now=319.0) is False
    assert ctrl.should_close_burst(all_tracks_recognized=False, now=320.0) is True
    assert ctrl.active is False
    assert ctrl.session_recognized is False

    # Before 60s recheck -> stays closed; at 60s -> re-opens!
    assert ctrl.on_occupancy(occupied=True, person_count=1, turned_on=False, now=379.0) is False
    assert ctrl.on_occupancy(occupied=True, person_count=1, turned_on=False, now=380.0) is True
    assert ctrl.active is True


def test_camera_worker_closes_4k_record_reader_after_recognition_and_reopens_on_second_person() -> (
    None
):
    emb = make_unit_embedding(101)
    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": [emb]})

    sharp_img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    detect_url = "rtsp://10.0.0.10:554/burst_sub"
    record_url = "rtsp://10.0.0.10:554/burst_main"

    person_count_box = [1]

    def detect_persons(frame, conf):
        return [
            PersonDetection(bbox=(10 + i * 20, 10, 150 + i * 20, 200), confidence=0.95)
            for i in range(person_count_box[0])
        ]

    factory = FakeFrameReaderFactory(
        frames_by_url={
            detect_url: [(sharp_img, 10.0), (sharp_img, 10.2)],
            # Warmup (10.0, 10.2), bracketed stillness recognition at 11.0,
            # then post-recognition frame at 13.5 (> 2.0s grace) -> record_reader MUST stop!
            record_url: [
                (sharp_img, 10.0),
                (sharp_img, 10.2),
                (sharp_img, 10.6),
                (sharp_img, 10.8),
                (sharp_img, 11.0),
                (sharp_img, 13.5),
            ],
        }
    )
    events = RecordingEvents()
    engine = VisionEngine(
        settings=VisionSettings(best_shot_window_s=0.3),
        events=events,
        matcher=index,
        person_detector=FakePersonDetector(detect_persons),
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
                    id="lab_burst",
                    name="Lab Burst",
                    detect_url=detect_url,
                    record_url=record_url,
                    min_frames_on=2,
                )
            ]
        )
        assert _wait_until(lambda: len(events.best_faces) >= 1, timeout_s=3.0)
        first_rec_reader = factory.readers_by_url[record_url][0]
        assert _wait_until(lambda: first_rec_reader.stopped_count >= 1, timeout_s=3.0)

        # Still occupied by 1 person -> record_reader stays CLOSED (no new reader created!)
        detect_reader = factory.readers_by_url[detect_url][0]
        detect_reader.push(sharp_img, 20.0)
        time.sleep(0.1)
        assert len(factory.readers_by_url[record_url]) == 1

        # Second person enters -> new record_reader opens on demand!
        person_count_box[0] = 2
        detect_reader.push(sharp_img, 21.0)
        assert _wait_until(lambda: len(factory.readers_by_url[record_url]) == 2, timeout_s=2.0)
    finally:
        engine.stop()
