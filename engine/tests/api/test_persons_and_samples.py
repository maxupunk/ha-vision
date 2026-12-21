"""Tests for persons CRUD, sample uploads, quality-gate 422s, identify, and capture_sample."""

from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ha_vision_engine.contracts import Match
from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine, make_embedding, make_jpeg, make_quality, make_shot


def _setup_camera(client: TestClient, *, enabled: bool = True) -> None:
    resp = client.put(
        "/api/config",
        json={
            "settings": {"recognition_threshold": 0.45, "review_margin": 0.10},
            "cameras": [
                {
                    "id": "recepcao",
                    "name": "Recepção",
                    "detect_url": "rtsp://10.0.0.10:554/ch2_sub",
                    "record_url": "rtsp://10.0.0.10:554/ch2_main",
                    "enabled": enabled,
                }
            ],
        },
    )
    assert resp.status_code == 200


def test_person_crud_and_unlink_entity(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, _, _, _ = api_env

    create_resp = client.post(
        "/api/persons",
        json={"name": "Maxuel", "person_entity_id": "person.maxuel"},
    )
    assert create_resp.status_code == 201
    person = create_resp.json()
    assert person["name"] == "Maxuel"
    assert person["person_entity_id"] == "person.maxuel"
    assert person["sample_count"] == 0
    pid = person["id"]

    # Duplicate name (case-insensitive) -> 409
    dup = client.post("/api/persons", json={"name": "maxuel"})
    assert dup.status_code == 409

    # Patch name only keeps person_entity_id intact
    patch1 = client.patch(f"/api/persons/{pid}", json={"name": "Maxuel S."})
    assert patch1.status_code == 200
    assert patch1.json()["name"] == "Maxuel S."
    assert patch1.json()["person_entity_id"] == "person.maxuel"

    # Patch person_entity_id=None explicitly unlinks
    patch2 = client.patch(f"/api/persons/{pid}", json={"person_entity_id": None})
    assert patch2.status_code == 200
    assert patch2.json()["person_entity_id"] is None

    # List persons
    listed = client.get("/api/persons").json()
    assert len(listed) == 1
    assert listed[0]["id"] == pid

    # Delete person
    del_resp = client.delete(f"/api/persons/{pid}")
    assert del_resp.status_code == 200
    assert client.get("/api/persons").json() == []
    assert client.delete(f"/api/persons/{pid}").status_code == 404
    # Person updates & delete clear recognition cooldown
    assert len(api_env[1].clear_cooldown_calls) >= 3


def test_upload_sample_reloads_face_index_and_delete_cleans_files(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, index, app = api_env
    pid = client.post("/api/persons", json={"name": "Debora"}).json()["id"]

    emb = make_embedding(101)
    shot = make_shot(camera_id="upload", seed=101)
    engine.analyze_handler = lambda _: [shot]

    upload_resp = client.post(
        f"/api/persons/{pid}/samples",
        files={"file": ("debora.jpg", make_jpeg(), "image/jpeg")},
    )
    assert upload_resp.status_code == 201
    sample = upload_resp.json()
    assert sample["person_id"] == pid
    assert sample["source"] == "upload"
    assert sample["image_url"] == f"/api/images/sample/{sample['id']}.jpg"

    # Instant FaceIndex reload (RF15)
    match = index.match(emb)
    assert match.person_id == pid
    assert match.score > 0.99

    # Sample image served cleanly
    img_resp = client.get(sample["image_url"])
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"] == "image/jpeg"
    assert img_resp.content == shot.crop_jpeg

    # Person sample_count updated
    persons = client.get("/api/persons").json()
    assert persons[0]["sample_count"] == 1

    # Delete sample removes file and updates FaceIndex immediately
    sample_file = app.state.media.root / "sample" / f"{sample['id']}.jpg"
    assert sample_file.is_file()
    del_resp = client.delete(f"/api/samples/{sample['id']}")
    assert del_resp.status_code == 200
    assert not sample_file.exists()
    assert index.match(emb).person_id is None


@pytest.mark.parametrize(
    ("reason", "shots_builder"),
    [
        ("no_face", lambda: []),
        (
            "multiple_faces",
            lambda: [
                make_shot(seed=1, bbox=(10, 10, 150, 150)),
                make_shot(seed=2, bbox=(200, 10, 340, 150)),
            ],
        ),
        (
            "blurry",
            lambda: [
                make_shot(
                    seed=3,
                    quality=make_quality(passed=False, reasons=("blurry",), sharpness=15.0),
                )
            ],
        ),
        (
            "too_small",
            lambda: [
                make_shot(
                    seed=4,
                    quality=make_quality(passed=False, reasons=("too_small",), size=32),
                )
            ],
        ),
        (
            "not_frontal",
            lambda: [
                make_shot(
                    seed=5,
                    quality=make_quality(passed=False, reasons=("not_frontal",), yaw=0.7),
                )
            ],
        ),
        (
            "low_confidence",
            lambda: [
                make_shot(
                    seed=6,
                    quality=make_quality(passed=False, reasons=("low_confidence",), det_score=0.3),
                )
            ],
        ),
    ],
)
def test_upload_sample_returns_422_with_quality_gate_reason(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
    reason: str,
    shots_builder,
) -> None:
    client, engine, _, _ = api_env
    pid = client.post("/api/persons", json={"name": f"Person_{reason}"}).json()["id"]
    engine.analyze_handler = lambda _: shots_builder()

    resp = client.post(
        f"/api/persons/{pid}/samples",
        files={"file": ("photo.jpg", make_jpeg(), "image/jpeg")},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["reason"] == reason
    assert isinstance(body["detail"], str) and body["detail"]


def test_identify_works_when_camera_disabled_and_enqueues_unknown_faces(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    _setup_camera(client, enabled=False)
    pid = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]

    known_shot = make_shot(camera_id="recepcao", seed=10)
    unknown_shot = make_shot(camera_id="recepcao", seed=20)
    engine.identify_handler = lambda cam_id, dur: [
        (known_shot, Match(person_id=pid, score=0.82)),  # high conf -> not queued
        (unknown_shot, Match(person_id=None, score=0.21)),  # unknown -> queued
    ]

    resp = client.post("/api/cameras/recepcao/identify", json={"duration_s": 2.5})
    assert resp.status_code == 200
    body = resp.json()
    assert body["camera_id"] == "recepcao"
    assert engine.identify_calls[-1] == ("recepcao", 2.5)
    assert len(body["results"]) == 2

    first, second = body["results"]
    assert first["known"] is True
    assert first["person_id"] == pid
    assert first["person"] == "Maxuel"
    assert first["face_id"] is None

    assert second["known"] is False
    assert second["person_id"] is None
    assert second["person"] is None
    assert second["face_id"] is not None

    faces = client.get("/api/faces?status=pending").json()
    assert faces["total"] == 1
    assert faces["items"][0]["id"] == second["face_id"]


def test_identify_updates_last_face_with_best_face_and_broadcasts_ws_event(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, app = api_env
    _setup_camera(client, enabled=False)
    pid = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]

    best_shot = make_shot(
        camera_id="recepcao",
        seed=15,
        ts=6000.0,
        quality=make_quality(score=0.92),
    )
    worst_shot = make_shot(
        camera_id="recepcao",
        seed=16,
        ts=6001.0,
        quality=make_quality(score=0.55),
    )
    # engine.identify returns results sorted descending by quality.score (best first)
    engine.identify_handler = lambda cam_id, dur: [
        (best_shot, Match(person_id=pid, score=0.88)),
        (worst_shot, Match(person_id=None, score=0.18)),
    ]

    with client.websocket_connect("/api/ws") as ws:
        ws.receive_json()  # initial snapshot
        resp = client.post("/api/cameras/recepcao/identify", json={"duration_s": 2.0})
        assert resp.status_code == 200

        evt1 = ws.receive_json()
        evt2 = ws.receive_json()
        assert evt1["type"] == "face_recognized"
        assert evt1["camera"] == "recepcao"
        assert evt1["person"] == "Maxuel"
        assert evt1["person_id"] == pid
        assert evt1["known"] is True
        assert evt2 == {"type": "faces_changed"}

    # RuntimeStateStore.last_face and latest/face.jpg MUST hold pairs[0] (best_shot), NOT worst!
    snap = app.state.state_store.build_snapshot_message()
    last_face = snap["cameras"]["recepcao"]["last_face"]
    assert last_face["person"] == "Maxuel"
    assert last_face["known"] is True
    assert last_face["ts"] == 6000.0
    assert client.get("/api/cameras/recepcao/latest/face.jpg").content == best_shot.crop_jpeg


def test_upload_sample_enforces_bounded_size_and_invalid_image_422(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ha_vision_engine.contracts import FaceValidationError

    client, engine, _, _ = api_env
    pid = client.post("/api/persons", json={"name": "UploadTest"}).json()["id"]

    # 1. invalid_image reason returned as HTTP 422
    def _raise_invalid(_bytes: bytes):
        raise FaceValidationError("invalid_image", "Uploaded file is not a valid image.")

    engine.analyze_handler = _raise_invalid
    bad_resp = client.post(
        f"/api/persons/{pid}/samples",
        files={"file": ("broken.jpg", b"not-a-jpeg", "image/jpeg")},
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["reason"] == "invalid_image"

    # 2. Bounded upload cap stops reading past MAX_UPLOAD_BYTES + 1 and returns 422
    monkeypatch.setattr("ha_vision_engine.api.routes.MAX_UPLOAD_BYTES", 512)
    monkeypatch.setattr("ha_vision_engine.services.vision_service.MAX_UPLOAD_BYTES", 512)
    oversize_resp = client.post(
        f"/api/persons/{pid}/samples",
        files={"file": ("big.jpg", b"\xff" * 4096, "image/jpeg")},
    )
    assert oversize_resp.status_code == 422
    assert "exceeds maximum size" in oversize_resp.json()["detail"]


def test_capture_sample_from_camera_and_error_cases(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, index, _ = api_env
    _setup_camera(client, enabled=True)
    pid = client.post("/api/persons", json={"name": "Dominik"}).json()["id"]

    # No face -> 422 no_face
    engine.identify_handler = lambda _c, _d: []
    no_face_resp = client.post(
        "/api/cameras/recepcao/capture_sample",
        json={"person_id": pid, "duration_s": 2.0},
    )
    assert no_face_resp.status_code == 422
    assert no_face_resp.json()["reason"] == "no_face"

    # Multiple faces -> 422 multiple_faces
    engine.identify_handler = lambda _c, _d: [
        (make_shot(camera_id="recepcao", seed=31), Match(None, 0.1)),
        (make_shot(camera_id="recepcao", seed=32), Match(None, 0.1)),
    ]
    multi_resp = client.post(
        "/api/cameras/recepcao/capture_sample",
        json={"person_id": pid},
    )
    assert multi_resp.status_code == 422
    assert multi_resp.json()["reason"] == "multiple_faces"

    # Single passing face -> 201 and reloads index
    good_shot = make_shot(camera_id="recepcao", seed=33)
    engine.identify_handler = lambda _c, _d: [(good_shot, Match(None, 0.1))]
    ok_resp = client.post(
        "/api/cameras/recepcao/capture_sample",
        json={"person_id": pid, "duration_s": 2.0},
    )
    assert ok_resp.status_code == 201
    sample = ok_resp.json()
    assert sample["source"] == "camera"
    assert sample["person_id"] == pid
    assert index.match(make_embedding(33)).person_id == pid
