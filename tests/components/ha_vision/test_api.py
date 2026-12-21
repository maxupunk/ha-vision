"""Tests for EngineClient HTTP and WebSocket API communication."""

from __future__ import annotations

from typing import Any

from aiohttp import web
import pytest

from custom_components.ha_vision.api import (
    EngineClient,
    EngineConnectionError,
    EngineError,
)
from custom_components.ha_vision.models import CameraConfig, EngineConfig, VisionSettings


async def _create_mock_engine_app(
    expected_key: str | None = "secret-key",
) -> tuple[web.Application, dict[str, Any]]:
    """Build an aiohttp web application mimicking the HA Vision engine API."""
    state: dict[str, Any] = {
        "last_headers": {},
        "last_body": None,
        "ws_headers": {},
        "ws_query": {},
    }

    def _check_auth(request: web.Request) -> web.Response | None:
        state["last_headers"] = dict(request.headers)
        if expected_key and request.headers.get("X-Api-Key") != expected_key:
            return web.json_response({"detail": "Invalid API key"}, status=401)
        return None

    async def health(request: web.Request) -> web.Response:
        return web.json_response(
            {
                "status": "ok",
                "version": "0.1.0",
                "device": "GPU",
                "models_loaded": True,
                "cameras_count": 1,
                "persons_count": 1,
            }
        )

    async def get_config(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.json_response(
            {
                "settings": VisionSettings().to_dict(),
                "cameras": [],
            }
        )

    async def put_config(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        body = await request.json()
        state["last_body"] = body
        return web.json_response(body)

    async def patch_camera(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        body = await request.json()
        state["last_body"] = body
        return web.json_response({"id": request.match_info["cam_id"], "enabled": body["enabled"]})

    async def identify(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.json_response(
            {
                "camera_id": request.match_info["cam_id"],
                "results": [
                    {
                        "person_id": "p1",
                        "person": "Maxuel",
                        "confidence": 0.91,
                        "known": True,
                        "face_id": None,
                        "quality": {"sharpness": 110.0},
                    }
                ],
            }
        )

    async def capture_sample(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        body = await request.json()
        return web.json_response(
            {
                "id": "s1",
                "person_id": body["person_id"],
                "source": "camera",
                "quality": {"sharpness": 99.0},
                "created_at": "2026-12-20T00:00:00Z",
                "image_url": "/api/images/sample/s1.jpg",
            }
        )

    async def latest_image(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        kind = request.match_info["kind"]
        if kind == "face":
            return web.Response(status=404)
        if kind == "snapshot":
            return web.Response(
                body=b"\xff\xd8\xffSNAP",
                content_type="image/jpeg",
                headers={"Cache-Control": "no-store"},
            )
        return web.Response(body=b"\xff\xd8\xffPERSON", content_type="image/jpeg")

    async def list_persons(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.json_response(
            [
                {
                    "id": "p1",
                    "name": "Maxuel",
                    "person_entity_id": "person.maxuel",
                    "sample_count": 2,
                    "created_at": "2026-12-20T00:00:00Z",
                }
            ]
        )

    async def create_person(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        body = await request.json()
        return web.json_response(
            {
                "id": "p2",
                "name": body["name"],
                "person_entity_id": body.get("person_entity_id"),
                "sample_count": 0,
                "created_at": "2026-12-20T00:00:00Z",
            }
        )

    async def patch_person(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        body = await request.json()
        state["last_body"] = body
        return web.json_response(
            {
                "id": request.match_info["pid"],
                "name": body.get("name", "Maxuel"),
                "person_entity_id": body.get("person_entity_id"),
                "sample_count": 2,
                "created_at": "2026-12-20T00:00:00Z",
            }
        )

    async def delete_ok(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.Response(status=204)

    async def upload_sample(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        reader = await request.multipart()
        part = await reader.next()
        assert part is not None
        raw = await part.read()
        if raw == b"blurry":
            return web.json_response(
                {"detail": "Face image is too blurry", "reason": "blurry"},
                status=422,
            )
        return web.json_response(
            {
                "id": "s_up",
                "person_id": request.match_info["pid"],
                "source": "upload",
                "quality": {"sharpness": 150.0},
                "created_at": "2026-12-20T00:00:00Z",
                "image_url": "/api/images/sample/s_up.jpg",
            }
        )

    async def list_faces(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.json_response(
            {
                "items": [
                    {
                        "id": "f1",
                        "camera_id": "laboratorio",
                        "ts": 1700000000.0,
                        "predicted_person_id": "p1",
                        "predicted_person": "Maxuel",
                        "confidence": 0.48,
                        "status": "pending",
                        "quality": {"sharpness": 90.0},
                        "image_url": "/api/images/face/f1.jpg",
                        "snapshot_url": "/api/images/snapshot/f1.jpg",
                    }
                ],
                "total": 1,
            }
        )

    async def post_action(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        return web.json_response({"ok": True})

    async def get_image(request: web.Request) -> web.Response:
        if err := _check_auth(request):
            return err
        if request.match_info["img_id"] == "missing":
            return web.Response(status=404)
        return web.Response(body=b"\xff\xd8\xffIMG", content_type="image/jpeg")

    async def server_error(request: web.Request) -> web.Response:
        return web.json_response({"detail": "Internal failure"}, status=500)

    async def ws_handler(request: web.Request) -> web.WebSocketResponse:
        state["ws_headers"] = dict(request.headers)
        state["ws_query"] = dict(request.query)
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_json({"type": "snapshot", "cameras": {}})
        await ws.send_json({"type": "faces_changed"})
        await ws.close()
        return ws

    app = web.Application()
    app.router.add_get("/api/health", health)
    app.router.add_get("/api/config", get_config)
    app.router.add_put("/api/config", put_config)
    app.router.add_patch("/api/cameras/{cam_id}", patch_camera)
    app.router.add_post("/api/cameras/{cam_id}/identify", identify)
    app.router.add_post("/api/cameras/{cam_id}/capture_sample", capture_sample)
    app.router.add_get("/api/cameras/{cam_id}/latest/{kind}.jpg", latest_image)
    app.router.add_get("/api/persons", list_persons)
    app.router.add_post("/api/persons", create_person)
    app.router.add_patch("/api/persons/{pid}", patch_person)
    app.router.add_delete("/api/persons/{pid}", delete_ok)
    app.router.add_post("/api/persons/{pid}/samples", upload_sample)
    app.router.add_delete("/api/samples/{sid}", delete_ok)
    app.router.add_get("/api/faces", list_faces)
    app.router.add_post("/api/faces/{fid}/assign", post_action)
    app.router.add_post("/api/faces/{fid}/discard", post_action)
    app.router.add_delete("/api/faces/{fid}", delete_ok)
    app.router.add_get("/api/images/{kind}/{img_id}.jpg", get_image)
    app.router.add_get("/api/boom", server_error)
    app.router.add_get("/api/ws", ws_handler)
    return app, state


async def test_engine_client_rest_and_ws(socket_enabled: Any, aiohttp_client: Any) -> None:
    """Verify REST methods, auth headers, 422 reasons, 404 images, and WS streaming."""
    app, state = await _create_mock_engine_app(expected_key="secret-key")
    test_client = await aiohttp_client(app)

    client = EngineClient(
        test_client.session,
        host=test_client.host,
        port=test_client.port,
        api_key="secret-key",
    )

    health = await client.health()
    assert health["status"] == "ok"

    cfg = EngineConfig(
        settings=VisionSettings(recognition_threshold=0.5),
        cameras=[
            CameraConfig(
                id="laboratorio",
                name="Laboratorio",
                detect_url="rtsp://10.0.0.10/sub",
            )
        ],
    )
    saved = await client.put_config(cfg)
    assert saved.settings.recognition_threshold == 0.5
    assert state["last_headers"]["X-Api-Key"] == "secret-key"

    await client.set_camera_enabled("laboratorio", False)
    assert state["last_body"] == {"enabled": False}

    results = await client.identify("laboratorio", duration_s=2.0)
    assert len(results) == 1
    assert results[0].person == "Maxuel"

    sample = await client.capture_sample("laboratorio", "p1", duration_s=2.0)
    assert sample.id == "s1"

    assert await client.get_camera_image("laboratorio", "person") == b"\xff\xd8\xffPERSON"
    assert await client.get_camera_image("laboratorio", "face") is None
    assert await client.get_camera_image("laboratorio", "snapshot") == b"\xff\xd8\xffSNAP"
    with pytest.raises(ValueError, match="Unsupported camera image kind"):
        await client.get_camera_image("laboratorio", "invalid")  # type: ignore[arg-type]

    persons = await client.list_persons()
    assert len(persons) == 1 and persons[0].name == "Maxuel"

    created = await client.create_person("Debora", person_entity_id="person.debora")
    assert created.id == "p2"

    # Explicit None unlinks person_entity_id; omitted field is not sent
    updated = await client.update_person("p1", person_entity_id=None)
    assert state["last_body"] == {"person_entity_id": None}
    assert updated.person_entity_id is None

    await client.delete_person("p2")

    uploaded = await client.upload_sample("p1", b"\xff\xd8\xffOK", "ok.jpg")
    assert uploaded.id == "s_up"

    with pytest.raises(EngineError) as exc_info:
        await client.upload_sample("p1", b"blurry", "blur.jpg")
    assert exc_info.value.status == 422
    assert exc_info.value.reason == "blurry"

    await client.delete_sample("s_up")

    faces_page = await client.list_faces(status="pending", limit=20, offset=0)
    assert faces_page.total == 1
    assert faces_page.items[0].id == "f1"

    await client.assign_face("f1", person_id="p1")
    await client.discard_face("f1")
    await client.delete_face("f1")

    assert await client.get_image("face", "f1") == b"\xff\xd8\xffIMG"
    assert await client.get_image("face", "missing") is None

    # WebSocket stream
    ws_msgs = [msg async for msg in client.ws_messages()]
    assert ws_msgs == [
        {"type": "snapshot", "cameras": {}},
        {"type": "faces_changed"},
    ]
    assert state["ws_headers"].get("X-Api-Key") == "secret-key"
    assert "api_key" not in state["ws_query"]

    # Wrong API key raises EngineError(401)
    bad_client = EngineClient(
        test_client.session,
        host=test_client.host,
        port=test_client.port,
        api_key="wrong",
    )
    with pytest.raises(EngineError) as auth_err:
        await bad_client.get_config()
    assert auth_err.value.status == 401

    # 5xx raises EngineConnectionError
    with pytest.raises(EngineConnectionError):
        await client._request_json("GET", "/api/boom")
