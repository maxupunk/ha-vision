"""Tests for face review queue, assignment/promotion, path traversal, and retention pruning."""

from __future__ import annotations

import json
import os
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ha_vision_engine.api.schemas import FaceQualitySchema
from ha_vision_engine.contracts import Match
from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine, make_embedding, make_jpeg, make_quality, make_shot


def test_review_queue_rule_assign_existing_and_new_person(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, index, app = api_env
    client.put(
        "/api/config",
        json={
            "settings": {"recognition_threshold": 0.45, "review_margin": 0.10},
            "cameras": [
                {
                    "id": "cozinha",
                    "name": "Cozinha",
                    "detect_url": "rtsp://10.0.0.10:554/ch6_sub",
                }
            ],
        },
    )
    existing_pid = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]

    # 1. High-confidence known face (>= 0.55) -> NOT queued
    engine.events.on_best_face(
        make_shot(camera_id="cozinha", seed=50, ts=1000.0),
        Match(person_id=existing_pid, score=0.80),
    )
    assert client.get("/api/faces?status=pending").json()["total"] == 0

    # 2. Low-confidence known face (0.45 <= 0.50 < 0.55) -> queued with predicted_person
    engine.events.on_best_face(
        make_shot(camera_id="cozinha", seed=51, ts=1001.0),
        Match(person_id=existing_pid, score=0.50),
    )
    # 3. Unknown face -> queued with predicted_person=None
    engine.events.on_best_face(
        make_shot(camera_id="cozinha", seed=52, ts=1002.0),
        Match(person_id=None, score=0.25),
    )

    page = client.get("/api/faces?status=pending&limit=1&offset=0").json()
    assert page["total"] == 2
    assert len(page["items"]) == 1
    newest = page["items"][0]
    assert newest["predicted_person"] is None
    assert newest["image_url"].startswith("/api/images/face/")
    assert newest["snapshot_url"].startswith("/api/images/snapshot/")

    # Serve both face crop and full snapshot
    assert client.get(newest["image_url"]).status_code == 200
    assert client.get(newest["snapshot_url"]).status_code == 200

    # Assign unknown face to a brand-new person
    assign_new = client.post(
        f"/api/faces/{newest['id']}/assign",
        json={"new_person_name": "Luadson"},
    )
    assert assign_new.status_code == 200
    assigned_body = assign_new.json()
    luadson_id = assigned_body["person"]["id"]
    assert assigned_body["person"]["name"] == "Luadson"
    assert assigned_body["face"]["status"] == "assigned"
    assert assigned_body["sample"]["source"] == "review"
    # Instant FaceIndex reload matches Luadson now
    assert index.match(make_embedding(52)).person_id == luadson_id

    # Deleting the review face afterward must NOT remove the promoted sample image!
    sample_url = assigned_body["sample"]["image_url"]
    assert client.delete(f"/api/faces/{newest['id']}").status_code == 200
    assert client.get(newest["image_url"]).status_code == 404
    assert client.get(sample_url).status_code == 200

    # Assign the low-confidence face to existing person
    remaining = client.get("/api/faces?status=pending").json()["items"]
    assert len(remaining) == 1
    low_conf = remaining[0]
    assert low_conf["predicted_person_id"] == existing_pid
    assert low_conf["predicted_person"] == "Maxuel"

    assign_existing = client.post(
        f"/api/faces/{low_conf['id']}/assign",
        json={"person_id": existing_pid},
    )
    assert assign_existing.status_code == 200
    assert index.match(make_embedding(51)).person_id == existing_pid
    assert client.get("/api/faces?status=pending").json()["total"] == 0
    assert client.get("/api/faces?status=assigned").json()["total"] == 1

    # Verify person delete also removes all sample files
    del_resp = client.delete(f"/api/persons/{luadson_id}")
    assert del_resp.status_code == 200
    assert client.get(sample_url).status_code == 404
    assert app.state.face_index.match(make_embedding(52)).person_id is None


def test_discard_face_and_path_traversal_protection(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    engine.events.on_best_face(
        make_shot(camera_id="laboratorio", seed=60, ts=2000.0),
        Match(person_id=None, score=0.1),
    )
    face_id = client.get("/api/faces?status=pending").json()["items"][0]["id"]

    disc = client.post(f"/api/faces/{face_id}/discard")
    assert disc.status_code == 200
    assert disc.json()["status"] == "discarded"
    assert client.get("/api/faces?status=pending").json()["total"] == 0
    assert client.get("/api/faces?status=discarded").json()["total"] == 1

    # Path traversal and invalid kind attempts must fail safely (400/404)
    for bad_path in [
        "/api/images/face/..%2F..%2Fetc%2Fpasswd.jpg",
        "/api/images/face/../../ha_vision.db.jpg",
        "/api/images/face/bad;id.jpg",
        "/api/images/unknownkind/abc123.jpg",
    ]:
        resp = client.get(bad_path)
        assert resp.status_code in (400, 404)


def test_retention_prunes_expired_overflow_and_orphans_without_touching_samples(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, app = api_env
    client.put(
        "/api/config",
        json={
            "settings": {"retention_days": 3, "max_review_faces": 2},
            "cameras": [],
        },
    )

    # Create a person + sample that must NEVER be removed by retention
    pid = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]
    engine.analyze_handler = lambda _: [make_shot(seed=70)]
    sample = client.post(
        f"/api/persons/{pid}/samples",
        files={"file": ("s.jpg", make_jpeg(), "image/jpeg")},
    ).json()

    now = 1_700_000_000.0
    # 1 expired face (5 days old)
    engine.events.on_best_face(
        make_shot(camera_id="lab", seed=71, ts=now - 5 * 86400),
        Match(None, 0.1),
    )
    # 3 recent faces (max_review_faces=2 -> oldest of these 3 should be pruned too)
    for idx in range(3):
        engine.events.on_best_face(
            make_shot(camera_id="lab", seed=72 + idx, ts=now - (3 - idx) * 60),
            Match(None, 0.1),
        )

    # Drop an orphan JPEG file on disk (older than the 60s grace period)
    orphan_path = app.state.media.root / "face" / "orphan_file.jpg"
    orphan_path.write_bytes(make_jpeg())
    os.utime(orphan_path, (now - 120.0, now - 120.0))

    stats = app.state.service.run_retention_once(now=now)
    assert stats["pruned_files"] == 4  # 2 pruned faces * (crop + snapshot)
    assert stats["orphans_removed"] == 1
    assert not orphan_path.exists()

    # Only the 2 newest review faces remain
    faces_page = client.get("/api/faces?status=all").json()
    assert faces_page["total"] == 2

    # Enrolled sample image is still intact
    assert client.get(sample["image_url"]).status_code == 200


def test_assign_and_sample_edge_cases(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    engine.events.on_best_face(
        make_shot(camera_id="lab", seed=80, ts=3000.0),
        Match(None, 0.1),
    )
    face_id = client.get("/api/faces?status=pending").json()["items"][0]["id"]

    # Missing both person_id and new_person_name -> 422
    assert client.post(f"/api/faces/{face_id}/assign", json={}).status_code == 422
    # Unknown face -> 404
    assert (
        client.post("/api/faces/missing/assign", json={"new_person_name": "Ana"}).status_code == 404
    )
    # Unknown person_id -> 404
    assert (
        client.post(f"/api/faces/{face_id}/assign", json={"person_id": "nope"}).status_code == 404
    )

    # Empty sample upload -> 422; unknown person -> 404
    pid = client.post("/api/persons", json={"name": "Ana"}).json()["id"]
    assert (
        client.post(
            f"/api/persons/{pid}/samples",
            files={"file": ("empty.jpg", b"", "image/jpeg")},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/persons/does-not-exist/samples",
            files={"file": ("a.jpg", make_jpeg(), "image/jpeg")},
        ).status_code
        == 404
    )


def test_backwards_compat_legacy_quality_json_without_pitch(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, app = api_env
    pid = client.post("/api/persons", json={"name": "LegacyPerson"}).json()["id"]

    legacy_quality = {
        "sharpness": 115.0,
        "size": 120,
        "yaw": 0.08,
        "roll": 3.5,
        "motion": 0.02,
        "det_score": 0.91,
        "score": 0.84,
        "passed": True,
        "reasons": [],
    }
    emb_blob = make_embedding(99).tobytes()
    crop_path = app.state.media.save_jpeg("face", "legacy_face", make_jpeg())
    snap_path = app.state.media.save_jpeg("snapshot", "legacy_face", make_jpeg())
    sample_path = app.state.media.save_jpeg("sample", "legacy_sample", make_jpeg())

    with app.state.db.transaction() as conn:
        conn.execute(
            """
            INSERT INTO faces (
                id, camera_id, ts, predicted_person_id, confidence,
                embedding, crop_path, snapshot_path, quality_json, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy_face",
                "laboratorio",
                time.time(),
                None,
                0.2,
                emb_blob,
                crop_path,
                snap_path,
                json.dumps(legacy_quality),
                "pending",
            ),
        )
        conn.execute(
            """
            INSERT INTO samples (
                id, person_id, source, embedding, crop_path, quality_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "legacy_sample",
                pid,
                "upload",
                emb_blob,
                sample_path,
                json.dumps(legacy_quality),
                time.time(),
            ),
        )

    # Reading legacy rows via API backfills pitch=0.0 cleanly
    faces = client.get("/api/faces?status=pending").json()["items"]
    assert len(faces) == 1
    assert faces[0]["quality"]["pitch"] == 0.0
    parsed_face_q = FaceQualitySchema.model_validate(faces[0]["quality"])
    assert parsed_face_q.pitch == 0.0

    samples = client.get(f"/api/persons/{pid}/samples").json()
    assert len(samples) == 1
    assert samples[0]["quality"]["pitch"] == 0.0

    # FaceQualitySchema itself also defaults missing pitch to 0.0
    assert FaceQualitySchema.model_validate(legacy_quality).pitch == 0.0

    # New faces preserve real pitch value
    engine.events.on_best_face(
        make_shot(camera_id="laboratorio", seed=100, quality=make_quality(pitch=0.14)),
        Match(None, 0.2),
    )
    all_faces = client.get("/api/faces?status=pending").json()["items"]
    newest = next(f for f in all_faces if f["id"] != "legacy_face")
    assert newest["quality"]["pitch"] == 0.14


def test_assign_face_prevents_double_click_and_updates_last_face_with_ws_event(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, app = api_env
    client.put(
        "/api/config",
        json={
            "settings": {"recognition_threshold": 0.45, "review_margin": 0.10},
            "cameras": [
                {
                    "id": "laboratorio",
                    "name": "Laboratório",
                    "detect_url": "rtsp://10.0.0.10:554/ch4_sub",
                }
            ],
        },
    )
    pid = client.post("/api/persons", json={"name": "Luadson"}).json()["id"]

    engine.events.on_best_face(
        make_shot(camera_id="laboratorio", seed=123, ts=5000.0),
        Match(person_id=None, score=0.22),
    )
    face_id = client.get("/api/faces?status=pending").json()["items"][0]["id"]
    snap_before = app.state.state_store.build_snapshot_message()
    assert snap_before["cameras"]["laboratorio"]["last_face"]["known"] is False
    assert snap_before["cameras"]["laboratorio"]["last_face"]["face_id"] == face_id

    with client.websocket_connect("/api/ws") as ws:
        ws.receive_json()  # initial snapshot
        resp1 = client.post(f"/api/faces/{face_id}/assign", json={"person_id": pid})
        assert resp1.status_code == 200

        events = [ws.receive_json() for _ in range(3)]
        types = [e["type"] for e in events]
        assert "face_recognized" in types
        assert "persons_changed" in types
        assert "faces_changed" in types
        face_evt = next(e for e in events if e["type"] == "face_recognized")
        assert face_evt["camera"] == "laboratorio"
        assert face_evt["known"] is True
        assert face_evt["person_id"] == pid
        assert face_evt["person"] == "Luadson"
        assert face_evt["face_id"] == face_id

    # RuntimeStateStore.last_face is updated immediately
    snap_after = app.state.state_store.build_snapshot_message()
    last_face = snap_after["cameras"]["laboratorio"]["last_face"]
    assert last_face["known"] is True
    assert last_face["person"] == "Luadson"
    assert last_face["person_id"] == pid

    # Second assign (double-click) returns 409 Conflict and does NOT create duplicate sample
    resp2 = client.post(f"/api/faces/{face_id}/assign", json={"person_id": pid})
    assert resp2.status_code == 409
    assert len(client.get(f"/api/persons/{pid}/samples").json()) == 1


def test_orphan_cleanup_grace_period_tmp_sweep_retention_zero_and_chunked_prune(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, app = api_env
    now = 1_700_000_000.0

    # 1. Orphan grace period (60s) & stale .jpg.tmp sweeping
    fresh_orphan = app.state.media.root / "face" / "fresh_orphan.jpg"
    old_orphan = app.state.media.root / "face" / "old_orphan.jpg"
    fresh_tmp = app.state.media.root / "snapshot" / "in_flight.jpg.tmp"
    old_tmp = app.state.media.root / "snapshot" / "stale_write.jpg.tmp"

    for p in (fresh_orphan, old_orphan, fresh_tmp, old_tmp):
        p.write_bytes(make_jpeg())

    os.utime(fresh_orphan, (now - 10.0, now - 10.0))
    os.utime(old_orphan, (now - 120.0, now - 120.0))
    os.utime(fresh_tmp, (now - 10.0, now - 10.0))
    os.utime(old_tmp, (now - 120.0, now - 120.0))

    removed = app.state.media.cleanup_orphans(set(), grace_period_s=60.0, now=now)
    assert removed == 2
    assert fresh_orphan.exists()
    assert fresh_tmp.exists()
    assert not old_orphan.exists()
    assert not old_tmp.exists()

    # 2. retention_days == 0 must NOT wipe newly captured pending faces
    client.put(
        "/api/config",
        json={"settings": {"retention_days": 0, "max_review_faces": 500}, "cameras": []},
    )
    engine.events.on_best_face(
        make_shot(camera_id="lab", seed=200, ts=now - 5.0),
        Match(None, 0.1),
    )
    stats_zero = app.state.service.run_retention_once(now=now)
    assert stats_zero["pruned_files"] == 0
    assert client.get("/api/faces?status=pending").json()["total"] == 1

    # 3. Chunked delete handles > 500 expired faces cleanly
    emb = make_embedding(201).tobytes()
    with app.state.db.transaction() as conn:
        conn.executemany(
            """
            INSERT INTO faces (
                id, camera_id, ts, predicted_person_id, confidence,
                embedding, crop_path, snapshot_path, quality_json, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    f"bulk_{i:04d}",
                    "lab",
                    now - 10 * 86400 + i,
                    None,
                    0.1,
                    emb,
                    f"face/bulk_{i:04d}.jpg",
                    f"snapshot/bulk_{i:04d}.jpg",
                    "{}",
                    "pending",
                )
                for i in range(600)
            ],
        )
    deleted_paths = app.state.service._face_repo.prune(
        retention_days=3,
        max_review_faces=500,
        now=now,
    )
    assert len(deleted_paths) == 1200
    assert client.get("/api/faces?status=all").json()["total"] == 1

