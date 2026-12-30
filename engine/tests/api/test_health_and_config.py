"""Tests for health, configuration persistence, camera toggle, latest images, and redaction."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ha_vision_engine import __version__
from ha_vision_engine.contracts import Match, VisionEngineProtocol, VisionSettings
from ha_vision_engine.services.redaction import CredentialRedactionFilter, redact_text
from ha_vision_engine.store import Database
from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine, make_jpeg, make_shot


def _sample_camera(cam_id: str = "laboratorio", enabled: bool = True) -> dict[str, Any]:
    return {
        "id": cam_id,
        "name": "Laboratório",
        "detect_url": "rtsp://admin:supersecret@10.0.0.10:554/cam/realmonitor?channel=4&subtype=1",
        "record_url": "rtsp://admin:supersecret@10.0.0.10:554/cam/realmonitor?channel=4&subtype=0",
        "fps": 3.0,
        "face_fps": 5.0,
        "enabled": enabled,
        "person_confidence": 0.55,
        "min_frames_on": 2,
        "off_delay_s": 12.0,
        "motion_threshold": 0.02,
        "heartbeat_s": 5.0,
    }


def test_health_endpoint_returns_expected_fields(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["version"] == __version__
    assert body["device"] == engine.device
    assert body["models_loaded"] is True
    assert body["cameras_count"] == 0
    assert body["persons_count"] == 0


def test_put_config_persists_across_restart_and_syncs_engine(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "persisted"
    app1, engine1, index1 = make_test_app(data_dir=data_dir)
    payload = {
        "settings": {
            "recognition_threshold": 0.52,
            "review_margin": 0.12,
            "min_face_size": 90,
            "min_sharpness": 75.0,
            "retention_days": 5,
            "max_review_faces": 250,
            "device": "GPU",
            "hwaccel": "vaapi",
        },
        "cameras": [_sample_camera("laboratorio"), _sample_camera("cozinha", enabled=False)],
    }

    with TestClient(app1) as client1:
        put_resp = client1.put("/api/config", json=payload)
        assert put_resp.status_code == 200
        saved = put_resp.json()
        assert saved["settings"]["recognition_threshold"] == 0.52
        assert saved["settings"]["hwaccel"] == "vaapi"
        assert len(saved["cameras"]) == 2
        assert len(engine1.cameras) == 2
        assert engine1.settings.recognition_threshold == 0.52
        assert index1.threshold == 0.52

        health = client1.get("/api/health").json()
        assert health["cameras_count"] == 2

    assert engine1.stopped is True

    # Restart app pointing to the same SQLite directory and verify full persistence
    app2, engine2, index2 = make_test_app(data_dir=data_dir)
    with TestClient(app2) as client2:
        get_resp = client2.get("/api/config")
        assert get_resp.status_code == 200
        loaded = get_resp.json()
        assert loaded["settings"]["recognition_threshold"] == 0.52
        assert loaded["settings"]["retention_days"] == 5
        assert [c["id"] for c in loaded["cameras"]] == ["laboratorio", "cozinha"]
        assert [c.id for c in engine2.cameras] == ["laboratorio", "cozinha"]
        assert index2.threshold == 0.52


def test_put_config_rejects_duplicate_camera_ids(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, _, _, _ = api_env
    resp = client.put(
        "/api/config",
        json={
            "settings": {},
            "cameras": [_sample_camera("dup"), _sample_camera("dup")],
        },
    )
    assert resp.status_code == 422


def test_patch_camera_toggles_enabled_and_persists(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    client.put("/api/config", json={"settings": {}, "cameras": [_sample_camera("laboratorio")]})

    resp = client.patch("/api/cameras/laboratorio", json={"enabled": False})
    assert resp.status_code == 200
    assert resp.json()["enabled"] is False
    assert engine.enabled_calls[-1] == ("laboratorio", False)

    cfg = client.get("/api/config").json()
    assert cfg["cameras"][0]["enabled"] is False

    missing = client.patch("/api/cameras/inexistente", json={"enabled": True})
    assert missing.status_code == 404


def test_latest_camera_images_404_then_jpeg(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    client.put("/api/config", json={"settings": {}, "cameras": [_sample_camera("laboratorio")]})

    assert client.get("/api/cameras/laboratorio/latest/person.jpg").status_code == 404
    assert client.get("/api/cameras/laboratorio/latest/face.jpg").status_code == 404

    person_jpg = make_jpeg(200, 150, (10, 200, 10))
    engine.events.on_person_detected("laboratorio", 1, person_jpg, 1700000000.0)

    shot = make_shot(camera_id="laboratorio", seed=7)
    engine.events.on_best_face(shot, Match(person_id=None, score=0.2))

    p_resp = client.get("/api/cameras/laboratorio/latest/person.jpg")
    assert p_resp.status_code == 200
    assert p_resp.headers["content-type"] == "image/jpeg"
    assert p_resp.headers["cache-control"] == "no-store"
    assert p_resp.content == person_jpg

    f_resp = client.get("/api/cameras/laboratorio/latest/face.jpg")
    assert f_resp.status_code == 200
    assert f_resp.headers["content-type"] == "image/jpeg"
    assert f_resp.headers["cache-control"] == "no-store"
    assert f_resp.content == shot.crop_jpeg


def test_latest_camera_snapshot_404_then_jpeg(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    assert isinstance(engine, VisionEngineProtocol)
    client.put("/api/config", json={"settings": {}, "cameras": [_sample_camera("laboratorio")]})

    assert client.get("/api/cameras/laboratorio/latest/snapshot.jpg").status_code == 404
    assert client.get("/api/cameras/unknown_cam/latest/snapshot.jpg").status_code == 404

    live_jpg = make_jpeg(320, 180, (50, 90, 220))
    engine.latest_frames["laboratorio"] = live_jpg

    resp = client.get("/api/cameras/laboratorio/latest/snapshot.jpg")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/jpeg"
    assert resp.headers["cache-control"] == "no-store"
    assert resp.content == live_jpg


def test_put_config_max_pitch_and_tightened_defaults(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env

    # Initial defaults match tightened contracts.py defaults
    initial = client.get("/api/config").json()["settings"]
    assert initial["max_pitch"] == 0.32
    assert initial["max_motion"] == 0.05
    assert initial["min_det_score"] == 0.78
    assert initial["min_sharpness"] == 80.0

    # PUT with empty settings uses updated schema defaults
    empty_put = client.put("/api/config", json={"settings": {}, "cameras": []})
    assert empty_put.status_code == 200
    empty_settings = empty_put.json()["settings"]
    assert empty_settings["max_pitch"] == 0.32
    assert empty_settings["max_motion"] == 0.05
    assert empty_settings["min_det_score"] == 0.78
    assert empty_settings["min_sharpness"] == 80.0

    # PUT with custom max_pitch persists and syncs to VisionEngine
    custom_put = client.put(
        "/api/config",
        json={"settings": {"max_pitch": 0.22}, "cameras": []},
    )
    assert custom_put.status_code == 200
    assert custom_put.json()["settings"]["max_pitch"] == 0.22
    assert engine.settings.max_pitch == 0.22

    # Invalid max_pitch out of [0.0, 1.0] -> 422
    bad_put = client.put(
        "/api/config",
        json={"settings": {"max_pitch": 1.5}, "cameras": []},
    )
    assert bad_put.status_code == 422


def test_backwards_compat_sqlite_config_without_max_pitch(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "legacy_db"
    db = Database(data_dir / "ha_vision.db")
    legacy_settings = {
        "recognition_threshold": 0.48,
        "review_margin": 0.10,
        "min_face_size": 80,
        "min_sharpness": 60.0,
        "max_motion": 0.08,
        "max_yaw": 0.35,
        "max_roll_deg": 20.0,
        "min_det_score": 0.6,
        "best_shot_window_s": 2.0,
        "recognition_cooldown_s": 30.0,
        "device": "CPU",
        "hwaccel": "vaapi",
        "retention_days": 3,
        "max_review_faces": 500,
        # Intentionally omitting max_pitch and adding an obsolete unknown key
        "deprecated_flag": True,
    }
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO config (key, value_json, updated_at) VALUES (?, ?, ?)",
            ("settings", json.dumps(legacy_settings), time.time()),
        )
    db.close()

    app, engine, _ = make_test_app(data_dir=data_dir)
    with TestClient(app) as client:
        resp = client.get("/api/config")
        assert resp.status_code == 200
        loaded = resp.json()["settings"]
        assert loaded["max_pitch"] == VisionSettings.max_pitch
        assert loaded["recognition_threshold"] == 0.48
        assert loaded["hwaccel"] == "vaapi"
        assert "deprecated_flag" not in loaded
        assert engine.settings.max_pitch == VisionSettings.max_pitch


def test_rtsp_credential_redaction_in_status_and_logs(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    _, engine, _, app = api_env
    raw_err = "ffmpeg failed connecting to rtsp://admin:topsecret99@10.0.0.10:554/stream1"
    engine.events.on_camera_status("laboratorio", "error", raw_err)

    snapshot = app.state.state_store.build_snapshot_message()
    cam_err = snapshot["cameras"]["laboratorio"]["error"]
    assert cam_err is not None
    assert "topsecret99" not in cam_err
    assert "admin" not in cam_err
    assert "***:***@10.0.0.10:554" in cam_err

    # Also test logging filter
    assert "secret" not in (redact_text("connect rtsp://u:secret@host:554/a") or "")
    filt = CredentialRedactionFilter()
    record = logging.LogRecord(
        name="test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Failed stream %s",
        args=("rtsp://user:mypass@10.0.0.10:554/ch1",),
        exc_info=None,
    )
    assert filt.filter(record) is True
    rendered = record.getMessage()
    assert "mypass" not in rendered
    assert "***:***@10.0.0.10:554" in rendered

    # Exception instances passed as log args (and numeric formatters preserved)
    exc = RuntimeError("ffprobe failed for rtsp://testuser:verysecret999@host:8554/stream")
    exc_record = logging.LogRecord(
        name="test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Stream error attempt %d for %s (%s)",
        args=(3, "rtsp://***:***@host:8554/stream", exc),
        exc_info=None,
    )
    assert filt.filter(exc_record) is True
    exc_rendered = exc_record.getMessage()
    assert "verysecret999" not in exc_rendered
    assert "testuser" not in exc_rendered
    assert "***:***@host:8554/stream" in exc_rendered
    assert "attempt 3" in exc_rendered

    # Traceback via exc_info also gets redacted
    try:
        raise RuntimeError("connect failed: rtsp://admin:tbsecret@10.0.0.10:554/ch1")
    except RuntimeError:
        import sys

        tb_record = logging.LogRecord(
            name="test",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="Unexpected failure",
            args=(),
            exc_info=sys.exc_info(),
        )
    assert filt.filter(tb_record) is True
    assert tb_record.exc_text is not None
    assert "tbsecret" not in tb_record.exc_text
    assert "***:***@10.0.0.10:554/ch1" in tb_record.exc_text


def test_nvr_query_path_redaction_and_placeholder_preservation(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
    monkeypatch,
) -> None:
    client, engine, _, app = api_env
    nvr_secret_url = (
        "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    )
    nvr_placeholder_url = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    monkeypatch.setenv("HA_VISION_NVR_PASSWORD", "SECRET")

    # Config storage and API responses must keep placeholder form, never expanded secret
    cam = _sample_camera("nvr_cam")
    cam["detect_url"] = nvr_placeholder_url
    cam["record_url"] = nvr_placeholder_url
    put_resp = client.put("/api/config", json={"settings": {}, "cameras": [cam]})
    assert put_resp.status_code == 200
    assert put_resp.json()["cameras"][0]["detect_url"] == nvr_placeholder_url
    assert "SECRET" not in put_resp.text

    get_resp = client.get("/api/config")
    assert get_resp.status_code == 200
    assert get_resp.json()["cameras"][0]["detect_url"] == nvr_placeholder_url
    assert "SECRET" not in get_resp.text

    # Camera status errors containing query/path credentials must be redacted
    engine.events.on_camera_status("nvr_cam", "error", f"ffmpeg failed opening {nvr_secret_url}")
    snapshot = app.state.state_store.build_snapshot_message()
    cam_err = snapshot["cameras"]["nvr_cam"]["error"]
    assert cam_err is not None
    assert "SECRET" not in cam_err
    assert (
        "rtsp://10.0.0.10:554/user=teste&password=***&channel=2&stream=1.sdp?real_stream"
        in cam_err
    )

    # CredentialRedactionFilter redacts NVR query/path credentials in msg, args, and exceptions
    filt = CredentialRedactionFilter()
    rec = logging.LogRecord(
        name="test",
        level=logging.WARNING,
        pathname=__file__,
        lineno=1,
        msg="Failed stream %s (%s)",
        args=(nvr_secret_url, RuntimeError("bad auth on user=teste&password=SECRET&channel=2")),
        exc_info=None,
    )
    assert filt.filter(rec) is True
    rendered = rec.getMessage()
    assert "SECRET" not in rendered
    assert "password=***&channel=2" in rendered


def test_default_create_app_wires_real_vision_engine_gracefully(tmp_path: Path) -> None:
    """Verify default factory wires real VisionEngine + FaceIndex even without ONNX files."""
    from ha_vision_engine.main import create_app

    app = create_app(
        data_dir=tmp_path / "data",
        models_dir=tmp_path / "empty_models",
        retention_interval_s=0.0,
    )
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["models_loaded"] is False
        assert body["cameras_count"] == 0
        assert body["persons_count"] == 0

        # Endpoints requiring loaded ML models must return HTTP 503 (not 500)
        client.put("/api/config", json={"settings": {}, "cameras": [_sample_camera("lab")]})
        pid = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]

        id_resp = client.post("/api/cameras/lab/identify", json={"duration_s": 1.0})
        assert id_resp.status_code == 503

        cap_resp = client.post(
            "/api/cameras/lab/capture_sample",
            json={"person_id": pid, "duration_s": 1.0},
        )
        assert cap_resp.status_code == 503

        up_resp = client.post(
            f"/api/persons/{pid}/samples",
            files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
        )
        assert up_resp.status_code == 503


def test_startup_hydrates_last_face_and_crop_jpeg_from_sqlite(
    make_test_app: Callable[..., tuple[FastAPI, FakeVisionEngine, FaceIndex]],
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "hydrate"
    app1, engine1, _ = make_test_app(data_dir=data_dir)
    with TestClient(app1) as client1:
        client1.put(
            "/api/config",
            json={
                "settings": {"recognition_threshold": 0.45, "review_margin": 0.10},
                "cameras": [_sample_camera("cozinha")],
            },
        )
        pid = client1.post("/api/persons", json={"name": "Luadson"}).json()["id"]
        older_shot = make_shot(camera_id="cozinha", seed=11, ts=1700000100.0)
        newest_shot = make_shot(camera_id="cozinha", seed=12, ts=1700000200.0)
        engine1.events.on_best_face(older_shot, Match(None, 0.2))
        engine1.events.on_best_face(newest_shot, Match(None, 0.25))
        faces = client1.get("/api/faces?status=pending").json()["items"]
        newest_id = faces[0]["id"]
        client1.post(f"/api/faces/{newest_id}/assign", json={"person_id": pid})

    # Restart app pointing to the same data_dir
    app2, _, _ = make_test_app(data_dir=data_dir)
    with TestClient(app2) as client2:
        with client2.websocket_connect("/api/ws") as ws:
            snap = ws.receive_json()
        cam = snap["cameras"]["cozinha"]
        assert cam["last_face"] is not None
        assert cam["last_face"]["face_id"] == newest_id
        assert cam["last_face"]["person_id"] == pid
        assert cam["last_face"]["person"] == "Luadson"
        assert cam["last_face"]["known"] is True
        assert cam["last_face_ts"] == 1700000200.0

        img_resp = client2.get("/api/cameras/cozinha/latest/face.jpg")
        assert img_resp.status_code == 200
        assert img_resp.content == newest_shot.crop_jpeg

