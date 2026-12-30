"""Tests for WebSocket /api/ws initial snapshot and thread-marshaled live events."""

from __future__ import annotations

import threading

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ha_vision_engine.contracts import Match
from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine, make_jpeg, make_shot


def test_websocket_snapshot_and_worker_thread_events(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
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
    person_id = client.post("/api/persons", json={"name": "Maxuel"}).json()["id"]

    with client.websocket_connect("/api/ws") as ws:
        # 1. Immediate snapshot on connect
        snapshot = ws.receive_json()
        assert snapshot["type"] == "snapshot"
        assert "laboratorio" in snapshot["cameras"]
        cam_state = snapshot["cameras"]["laboratorio"]
        assert cam_state["occupancy"] is False
        assert cam_state["person_count"] == 0
        assert cam_state["last_face"] is None
        assert cam_state["last_person_ts"] is None
        assert cam_state["last_face_ts"] is None

        # 2. Emit events from a separate worker thread (just like real CameraWorker)
        def _worker() -> None:
            engine.events.on_camera_status("laboratorio", "online", None)
            engine.events.on_state("laboratorio", True, 1, 1700000010.0)
            engine.events.on_person_detected("laboratorio", 1, make_jpeg(), 1700000010.5)
            engine.events.on_best_face(
                make_shot(camera_id="laboratorio", seed=88, ts=1700000011.0),
                Match(person_id=person_id, score=0.50),  # low conf -> triggers faces_changed too
            )

        t = threading.Thread(target=_worker)
        t.start()
        t.join(timeout=5.0)

        received = [ws.receive_json() for _ in range(5)]
        types = [m["type"] for m in received]
        assert types == [
            "camera_status",
            "state",
            "person_detected",
            "face_recognized",
            "faces_changed",
        ]

        assert received[0] == {
            "type": "camera_status",
            "camera": "laboratorio",
            "status": "online",
            "error": None,
        }
        assert received[1]["occupancy"] is True
        assert received[1]["person_count"] == 1
        assert received[1]["last_person_ts"] is None
        assert received[1]["last_face_ts"] is None
        assert received[2]["count"] == 1

        face_evt = received[3]
        assert face_evt["camera"] == "laboratorio"
        assert face_evt["person_id"] == person_id
        assert face_evt["person"] == "Maxuel"
        assert face_evt["known"] is True
        assert face_evt["face_id"] is not None

        # 3. Subsequent state event carries updated capture timestamps
        engine.events.on_state("laboratorio", False, 0, 1700000020.0)
        state_after = ws.receive_json()
        assert state_after["type"] == "state"
        assert state_after["last_person_ts"] == 1700000010.5
        assert state_after["last_face_ts"] == 1700000011.0

        # 4. REST mutation broadcasts persons_changed
        client.post("/api/persons", json={"name": "Debora"})
        persons_evt = ws.receive_json()
        assert persons_evt == {"type": "persons_changed"}

    # 5. New connection sees updated snapshot including last_face and capture timestamps
    with client.websocket_connect("/api/ws") as ws2:
        snap2 = ws2.receive_json()
        assert snap2["type"] == "snapshot"
        lab = snap2["cameras"]["laboratorio"]
        assert lab["occupancy"] is False
        assert lab["person_count"] == 0
        assert lab["status"] == "online"
        assert lab["last_face"] is not None
        assert lab["last_face"]["person"] == "Maxuel"
        assert lab["last_person_ts"] == 1700000010.5
        assert lab["last_face_ts"] == 1700000011.0


async def test_ws_hub_broadcast_is_concurrent_and_evicts_timed_out_clients() -> None:
    import asyncio
    import time

    from ha_vision_engine.services.ws_hub import WebSocketHub

    hub = WebSocketHub(send_timeout_s=0.15)

    class HealthyWS:
        def __init__(self) -> None:
            self.sent: list[dict] = []
            self.closed = False

        async def accept(self) -> None:
            pass

        async def send_json(self, msg: dict) -> None:
            self.sent.append(msg)

        async def close(self) -> None:
            self.closed = True

    class StuckWS:
        def __init__(self) -> None:
            self.closed = False
            self._connected = False

        async def accept(self) -> None:
            pass

        async def send_json(self, msg: dict) -> None:
            if not self._connected:
                self._connected = True
                return
            await asyncio.sleep(5.0)

        async def close(self) -> None:
            self.closed = True

    healthy = HealthyWS()
    stuck = StuckWS()
    await hub.connect(healthy, {"type": "snapshot"})  # type: ignore[arg-type]
    await hub.connect(stuck, {"type": "snapshot"})  # type: ignore[arg-type]
    assert hub.connection_count == 2

    start = time.monotonic()
    await hub.broadcast({"type": "faces_changed"})
    elapsed = time.monotonic() - start

    # Broadcast finished in ~0.15s (not 5.0s), healthy client received it, stuck client evicted
    assert elapsed < 1.0
    assert healthy.sent[-1] == {"type": "faces_changed"}
    assert stuck.closed is True
    assert hub.connection_count == 1


def test_attention_event_and_camera_option(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
) -> None:
    client, engine, _, _ = api_env
    camera = {"id": "lab", "name": "Lab", "detect_url": "rtsp://192.0.2.1/sub", "attention": True}
    client.put("/api/config", json={"settings": {}, "cameras": [camera]})
    assert engine.cameras[0].attention is True
    # The option survives a detection toggle, which reads the stored configuration.
    client.patch("/api/cameras/lab", json={"enabled": False})
    assert client.get("/api/config").json()["cameras"][0]["attention"] is True

    person_id = client.post("/api/persons", json={"name": "Ana"}).json()["id"]
    with client.websocket_connect("/api/ws") as ws:
        ws.receive_json()
        engine.events.on_attention(
            make_shot(camera_id="lab", ts=1.0), Match(person_id="removed", score=0.9)
        )
        engine.events.on_attention(
            make_shot(camera_id="lab", ts=2.0), Match(person_id=person_id, score=0.81234)
        )
        assert ws.receive_json() == {
            "type": "attention",
            "camera": "lab",
            "person_id": person_id,
            "person": "Ana",
            "confidence": 0.8123,
            "ts": 2.0,
        }

    # Only a gaze that was announced can be labelled, and only once.
    def label(ts: float) -> int:
        payload = {"ts": ts, "intended": False}
        return client.post("/api/cameras/lab/gaze_label", json=payload).status_code

    assert [label(1.0), label(2.0), label(2.0)] == [404, 201, 404]
