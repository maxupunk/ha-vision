"""Tests for HA Vision WebSocket API commands and live subscriptions."""

from __future__ import annotations

from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock

from homeassistant.config_entries import ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.ha_vision.api import EngineConnectionError, EngineError
from custom_components.ha_vision.const import (
    CONF_CAMERA_ID,
    DOMAIN,
    SUBENTRY_TYPE_CAMERA,
    signal_camera_state,
    signal_connection_changed,
    signal_faces_changed,
    signal_persons_changed,
)
from custom_components.ha_vision.hub import HaVisionHub, HaVisionRuntimeData
from custom_components.ha_vision.models import (
    CameraState,
    EngineConfig,
    FaceSample,
    IdentifyResult,
    LastFace,
    Person,
    ReviewFace,
    ReviewFacesPage,
    VisionSettings,
)
from custom_components.ha_vision.websocket_api import async_register_commands


def _setup_entry_and_ws(hass: HomeAssistant) -> tuple[MockConfigEntry, MagicMock, HaVisionHub]:
    """Register WS commands and attach a MockConfigEntry with mocked client + hub."""
    async_register_commands(hass)

    person = Person(
        id="p-1",
        name="Maxuel",
        person_entity_id="person.maxuel",
        sample_count=3,
        created_at="2026-12-20T20:00:00Z",
    )
    sample = FaceSample(
        id="s-1",
        person_id="p-1",
        source="upload",
        quality={"sharpness": 98.5, "size": 128},
        created_at="2026-12-20T20:01:00Z",
        image_url="/api/images/sample/s-1.jpg",
    )
    face = ReviewFace(
        id="f-1",
        camera_id="laboratorio",
        ts=1700000100.0,
        predicted_person_id="p-1",
        predicted_person="Maxuel",
        confidence=0.49,
        status="pending",
        quality={"sharpness": 85.0, "motion": 0.02, "size": 110},
        image_url="/api/images/face/f-1.jpg",
        snapshot_url="/api/images/snapshot/f-1.jpg",
    )

    client = MagicMock()
    client.health = AsyncMock(
        return_value={
            "status": "ok",
            "version": "0.1.0",
            "device": "GPU",
            "models_loaded": True,
            "cameras_count": 1,
            "persons_count": 1,
        }
    )
    client.get_config = AsyncMock(
        return_value=EngineConfig(settings=VisionSettings(recognition_threshold=0.48))
    )
    client.list_persons = AsyncMock(return_value=[person])
    client.create_person = AsyncMock(
        return_value=Person(id="p-2", name="Debora", person_entity_id="person.debora")
    )
    client.update_person = AsyncMock(
        return_value=Person(id="p-1", name="Maxuel Silva", person_entity_id="person.maxuel")
    )
    client.delete_person = AsyncMock(return_value=None)
    client.list_samples = AsyncMock(return_value=[sample])
    client.delete_sample = AsyncMock(return_value=None)
    client.list_faces = AsyncMock(return_value=ReviewFacesPage(items=[face], total=1))
    client.assign_face = AsyncMock(return_value={"status": "assigned", "person_id": "p-1"})
    client.discard_face = AsyncMock(return_value={"status": "discarded"})
    client.delete_face = AsyncMock(return_value=None)
    client.set_camera_enabled = AsyncMock(return_value={"id": "laboratorio", "enabled": False})
    client.identify = AsyncMock(
        return_value=[
            IdentifyResult(
                person_id="p-1",
                person="Maxuel",
                confidence=0.91,
                known=True,
                face_id="f-99",
                quality={"score": 0.88},
            )
        ]
    )
    client.capture_sample = AsyncMock(return_value=sample)

    cam_subentry = ConfigSubentry(
        data=MappingProxyType({CONF_CAMERA_ID: "laboratorio", CONF_NAME: "Laboratório"}),
        subentry_type=SUBENTRY_TYPE_CAMERA,
        title="Laboratório",
        unique_id="laboratorio",
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="HA Vision",
        data={"host": "127.0.0.1"},
        subentries_data=[
            {
                "data": dict(cam_subentry.data),
                "subentry_type": SUBENTRY_TYPE_CAMERA,
                "title": "Laboratório",
                "unique_id": "laboratorio",
            }
        ],
    )
    entry.add_to_hass(hass)

    hub = HaVisionHub(hass, entry, client)
    hub.connected = True
    hub.cameras["laboratorio"] = CameraState(
        camera_id="laboratorio",
        occupancy=True,
        person_count=1,
        status="online",
        enabled=True,
        last_person_ts=1700000010.0,
        last_face_ts=1700000000.0,
        last_face=LastFace(
            person_id="p-1",
            person="Maxuel",
            confidence=0.92,
            known=True,
            face_id="f-0",
            ts=1700000000.0,
        ),
    )
    entry.runtime_data = HaVisionRuntimeData(client=client, hub=hub)
    return entry, client, hub


async def test_ws_info_and_ha_persons(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test ha_vision/info returns cameras with signed URLs, persons, and HA person.* entities."""
    entry, _, _ = _setup_entry_and_ws(hass)
    hass.states.async_set("person.maxuel", "home", {"friendly_name": "Maxuel"})
    hass.states.async_set("person.debora", "not_home", {"friendly_name": "Debora"})

    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "ha_vision/info"})
    resp = await ws.receive_json()

    assert resp["success"] is True
    result = resp["result"]
    assert result["entry_id"] == entry.entry_id
    assert result["connected"] is True
    assert result["health"]["device"] == "GPU"
    assert result["settings"]["recognition_threshold"] == 0.48
    assert len(result["cameras"]) == 1
    cam = result["cameras"][0]
    assert cam["id"] == "laboratorio"
    assert cam["name"] == "Laboratório"
    assert cam["occupancy"] is True
    assert cam["last_person_ts"] == 1700000010.0
    assert cam["last_face_ts"] == 1700000000.0
    assert "authSig=" in cam["last_person_url"]
    assert "authSig=" in cam["last_face_url"]
    assert (
        f"/api/ha_vision/image/{entry.entry_id}/camera_snapshot/laboratorio"
        in cam["snapshot_url"]
    )
    assert "authSig=" in cam["snapshot_url"]
    assert len(result["persons"]) == 1
    assert result["persons"][0]["name"] == "Maxuel"
    assert [p["entity_id"] for p in result["ha_persons"]] == ["person.debora", "person.maxuel"]


async def test_ws_serialize_camera_null_urls_without_captures_and_offline_snapshot(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Empty cameras omit person/face URLs (no 404s); snapshot_url is only set when online."""
    entry, _, hub = _setup_entry_and_ws(hass)
    hub.cameras["cozinha"] = CameraState(
        camera_id="cozinha",
        status="online",
        enabled=True,
        last_person_ts=None,
        last_face_ts=None,
        last_face=None,
    )
    hub.cameras["fachada"] = CameraState(
        camera_id="fachada",
        status="offline",
        enabled=True,
        last_person_ts=None,
        last_face_ts=None,
        last_face=None,
    )
    hub.cameras["recepcao"] = CameraState(
        camera_id="recepcao",
        status="online",
        enabled=True,
        last_person_ts=None,
        last_face_ts=1700000500.0,
        last_face=None,
    )

    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "ha_vision/info"})
    resp = await ws.receive_json()
    assert resp["success"] is True

    by_id = {cam["id"]: cam for cam in resp["result"]["cameras"]}

    # Online camera with no captures yet -> snapshot_url present, person/face URLs None
    cozinha = by_id["cozinha"]
    assert cozinha["last_person_url"] is None
    assert cozinha["last_face_url"] is None
    assert cozinha["last_person_ts"] is None
    assert cozinha["last_face_ts"] is None
    assert (
        f"/api/ha_vision/image/{entry.entry_id}/camera_snapshot/cozinha"
        in cozinha["snapshot_url"]
    )
    assert "authSig=" in cozinha["snapshot_url"]

    # Offline camera -> snapshot_url, last_person_url, last_face_url all None
    fachada = by_id["fachada"]
    assert fachada["snapshot_url"] is None
    assert fachada["last_person_url"] is None
    assert fachada["last_face_url"] is None

    # Camera with last_face_ts populated (e.g. via identify) -> last_face_url signed
    recepcao = by_id["recepcao"]
    assert recepcao["last_person_url"] is None
    assert recepcao["last_face_ts"] == 1700000500.0
    assert "authSig=" in recepcao["last_face_url"]
    assert "authSig=" in recepcao["snapshot_url"]


async def test_ws_persons_and_samples_crud(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test persons and samples CRUD commands with signed URLs."""
    entry, client, _ = _setup_entry_and_ws(hass)
    ws = await hass_ws_client(hass)

    # list persons
    await ws.send_json({"id": 1, "type": "ha_vision/persons/list"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["persons"][0]["id"] == "p-1"

    # create person
    await ws.send_json(
        {
            "id": 2,
            "type": "ha_vision/persons/create",
            "name": "Debora",
            "person_entity_id": "person.debora",
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["id"] == "p-2"
    client.create_person.assert_awaited_once_with("Debora", person_entity_id="person.debora")

    # update person
    await ws.send_json(
        {
            "id": 3,
            "type": "ha_vision/persons/update",
            "person_id": "p-1",
            "name": "Maxuel Silva",
            "person_entity_id": "person.maxuel",
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["name"] == "Maxuel Silva"

    # list samples -> signed image_url
    await ws.send_json({"id": 4, "type": "ha_vision/samples/list", "person_id": "p-1"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    sample = resp["result"]["samples"][0]
    assert sample["id"] == "s-1"
    assert f"/api/ha_vision/image/{entry.entry_id}/sample/s-1" in sample["image_url"]
    assert "authSig=" in sample["image_url"]

    # delete sample
    await ws.send_json({"id": 5, "type": "ha_vision/samples/delete", "sample_id": "s-1"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {"deleted": True, "sample_id": "s-1"}

    # delete person
    await ws.send_json({"id": 6, "type": "ha_vision/persons/delete", "person_id": "p-1"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {"deleted": True, "person_id": "p-1"}


async def test_ws_faces_and_bulk_discard(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test review faces list, assign, discard, bulk_discard, and delete commands."""
    entry, client, _ = _setup_entry_and_ws(hass)
    ws = await hass_ws_client(hass)

    # list faces -> signed image_url + snapshot_url
    await ws.send_json(
        {"id": 1, "type": "ha_vision/faces/list", "status": "pending", "limit": 20, "offset": 0}
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["total"] == 1
    face = resp["result"]["items"][0]
    assert f"/api/ha_vision/image/{entry.entry_id}/face/f-1" in face["image_url"]
    assert f"/api/ha_vision/image/{entry.entry_id}/snapshot/f-1" in face["snapshot_url"]
    assert "authSig=" in face["image_url"]
    assert "authSig=" in face["snapshot_url"]

    # assign face validation (neither person_id nor new_person_name)
    await ws.send_json({"id": 2, "type": "ha_vision/faces/assign", "face_id": "f-1"})
    resp = await ws.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "invalid_format"

    # assign face to existing person
    await ws.send_json(
        {"id": 3, "type": "ha_vision/faces/assign", "face_id": "f-1", "person_id": "p-1"}
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    client.assign_face.assert_awaited_once_with("f-1", person_id="p-1", new_person_name=None)

    # discard single face
    await ws.send_json({"id": 4, "type": "ha_vision/faces/discard", "face_id": "f-1"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {"discarded": True, "face_id": "f-1"}

    # bulk discard (with partial failure handled cleanly)
    client.discard_face.side_effect = [
        {"status": "discarded"},
        EngineError("Not found", status=404, reason="not_found"),
    ]
    await ws.send_json(
        {"id": 5, "type": "ha_vision/faces/bulk_discard", "face_ids": ["f-1", "f-missing"]}
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["discarded"] == ["f-1"]
    assert len(resp["result"]["failed"]) == 1
    assert resp["result"]["failed"][0]["face_id"] == "f-missing"

    # delete face
    await ws.send_json({"id": 6, "type": "ha_vision/faces/delete", "face_id": "f-1"})
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"] == {"deleted": True, "face_id": "f-1"}


async def test_ws_camera_commands_and_error_mapping(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test set_enabled, identify, capture_sample, and engine error mapping."""
    entry, client, hub = _setup_entry_and_ws(hass)
    ws = await hass_ws_client(hass)

    # set_enabled
    await ws.send_json(
        {
            "id": 1,
            "type": "ha_vision/cameras/set_enabled",
            "camera_id": "laboratorio",
            "enabled": False,
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert hub.cameras["laboratorio"].enabled is False

    # identify
    await ws.send_json(
        {
            "id": 2,
            "type": "ha_vision/cameras/identify",
            "camera_id": "laboratorio",
            "duration_s": 2.5,
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert resp["result"]["results"][0]["person"] == "Maxuel"
    client.identify.assert_awaited_once_with("laboratorio", duration_s=2.5)

    # capture_sample success
    await ws.send_json(
        {
            "id": 3,
            "type": "ha_vision/cameras/capture_sample",
            "camera_id": "laboratorio",
            "person_id": "p-1",
            "duration_s": 3.0,
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is True
    assert f"/api/ha_vision/image/{entry.entry_id}/sample/s-1" in resp["result"]["image_url"]

    # capture_sample 422 quality error maps reason to WS error code
    client.capture_sample.side_effect = EngineError("Too blurry", status=422, reason="blurry")
    await ws.send_json(
        {
            "id": 4,
            "type": "ha_vision/cameras/capture_sample",
            "camera_id": "laboratorio",
            "person_id": "p-1",
        }
    )
    resp = await ws.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "blurry"

    # engine unavailable maps cleanly
    client.identify.side_effect = EngineConnectionError("connection refused")
    await ws.send_json(
        {"id": 5, "type": "ha_vision/cameras/identify", "camera_id": "laboratorio"}
    )
    resp = await ws.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "engine_unavailable"


async def test_ws_subscribe_events_and_cleanup(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
) -> None:
    """Test ha_vision/subscribe streams dispatcher signals and cleans up on unsubscribe."""
    entry, _, hub = _setup_entry_and_ws(hass)
    ws = await hass_ws_client(hass)

    await ws.send_json({"id": 10, "type": "ha_vision/subscribe", "entry_id": entry.entry_id})
    resp = await ws.receive_json()
    assert resp["success"] is True

    # Emit all 4 hub dispatcher signals
    async_dispatcher_send(hass, signal_camera_state(entry.entry_id), "laboratorio")
    ev1 = await ws.receive_json()
    assert ev1["type"] == "event"
    assert ev1["event"] == {"event": "camera_state", "camera_id": "laboratorio"}

    async_dispatcher_send(hass, signal_persons_changed(entry.entry_id))
    ev2 = await ws.receive_json()
    assert ev2["event"] == {"event": "persons_changed"}

    async_dispatcher_send(hass, signal_faces_changed(entry.entry_id))
    ev3 = await ws.receive_json()
    assert ev3["event"] == {"event": "faces_changed"}

    hub.connected = False
    async_dispatcher_send(hass, signal_connection_changed(entry.entry_id))
    ev4 = await ws.receive_json()
    assert ev4["event"] == {"event": "connection_changed", "connected": False}

    # Unsubscribe and ensure no further dispatcher listeners remain registered
    await ws.send_json({"id": 11, "type": "unsubscribe_events", "subscription": 10})
    unsub_resp = await ws.receive_json()
    assert unsub_resp["success"] is True

    # Fire signals again and verify a subsequent command returns immediately without stray events
    async_dispatcher_send(hass, signal_faces_changed(entry.entry_id))
    await ws.send_json({"id": 12, "type": "ha_vision/persons/list"})
    next_msg = await ws.receive_json()
    assert next_msg["id"] == 12
    assert next_msg["type"] == "result"


async def test_ws_requires_admin_and_handles_missing_entry(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Non-admin users are rejected, and missing entries return not_found."""
    async_register_commands(hass)

    # No entry loaded -> not_found for admin
    admin_ws = await hass_ws_client(hass)
    await admin_ws.send_json({"id": 1, "type": "ha_vision/info"})
    resp = await admin_ws.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "not_found"

    # Non-admin user -> unauthorized
    non_admin_ws = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    await non_admin_ws.send_json({"id": 2, "type": "ha_vision/info"})
    resp = await non_admin_ws.receive_json()
    assert resp["success"] is False
    assert resp["error"]["code"] == "unauthorized"


async def test_ws_cameras_add_placeholder_validation_and_reload(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Test ha_vision/cameras/add with placeholder URLs, validation, admin check, and reload."""
    from unittest.mock import patch

    from .conftest import FakeEngineClient, create_mock_entry, setup_integration

    entry = create_mock_entry(subentries=[])
    fake_client = FakeEngineClient()
    await setup_integration(hass, entry, fake_client)

    detect_url = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    record_url = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=0.sdp?real_stream"
    )

    # Non-admin user is rejected
    non_admin_ws = await hass_ws_client(hass, access_token=hass_read_only_access_token)
    await non_admin_ws.send_json(
        {
            "id": 1,
            "type": "ha_vision/cameras/add",
            "name": "Recepção Assistência",
            "detect_url": detect_url,
            "record_url": record_url,
        }
    )
    resp_unauth = await non_admin_ws.receive_json()
    assert resp_unauth["success"] is False
    assert resp_unauth["error"]["code"] == "unauthorized"

    ws = await hass_ws_client(hass)

    # Invalid URL is rejected
    await ws.send_json(
        {
            "id": 2,
            "type": "ha_vision/cameras/add",
            "name": "Recepção Assistência",
            "detect_url": "not-a-valid-url",
        }
    )
    resp_invalid = await ws.receive_json()
    assert resp_invalid["success"] is False
    assert resp_invalid["error"]["code"] == "invalid_url"

    # Valid RTSP camera with {HA_VISION_NVR_PASSWORD} succeeds and reloads entities + config
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        await ws.send_json(
            {
                "id": 3,
                "type": "ha_vision/cameras/add",
                "name": "Recepção Assistência",
                "detect_url": detect_url,
                "record_url": record_url,
                "fps": 3.0,
                "face_fps": 5.0,
            }
        )
        resp_ok = await ws.receive_json()
        await hass.async_block_till_done()

    assert resp_ok["success"] is True
    result = resp_ok["result"]
    assert result["camera_id"] == "recepcao_assistencia"
    assert result["title"] == "Recepção Assistência"
    assert result["subentry_id"] in entry.subentries

    sub = entry.subentries[result["subentry_id"]]
    assert sub.data["detect_url"] == detect_url
    assert sub.data["record_url"] == record_url
    assert sub.data["fps"] == 3.0
    assert sub.data["face_fps"] == 5.0

    # Reload pushed config to engine and created expected camera entities
    assert any(
        cam.id == "recepcao_assistencia" and cam.detect_url == detect_url
        for cam in fake_client.pushed_configs[-1].cameras
    )
    assert hass.states.get("binary_sensor.recepcao_assistencia_person_occupancy") is not None

    # Duplicate camera slug is rejected
    await ws.send_json(
        {
            "id": 4,
            "type": "ha_vision/cameras/add",
            "name": "Recepcao Assistencia",
            "detect_url": detect_url,
        }
    )
    resp_dup = await ws.receive_json()
    assert resp_dup["success"] is False
    assert resp_dup["error"]["code"] == "duplicate_camera"

    await hass.config_entries.async_unload(entry.entry_id)
