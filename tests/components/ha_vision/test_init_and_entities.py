"""Tests for HA Vision entry setup, entities, WS hub events, and dynamic person lifecycle."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.ha_vision.api import EngineConnectionError
from custom_components.ha_vision.const import (
    EVENT_FACE_RECOGNIZED,
    EVENT_PERSON_DETECTED,
)
from custom_components.ha_vision.models import Person

from .conftest import (
    FakeEngineClient,
    create_mock_entry,
    make_ha_camera_subentry,
    make_rtsp_camera_subentry,
    setup_integration,
)


async def test_setup_entry_not_ready_when_engine_unreachable(hass: HomeAssistant) -> None:
    """ConfigEntryNotReady is triggered when engine health fails."""
    fake_client = FakeEngineClient()
    fake_client.health_error = EngineConnectionError("connection refused")
    entry = create_mock_entry()
    entry.add_to_hass(hass)

    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_pushes_config_including_ha_camera_stream(hass: HomeAssistant) -> None:
    """Entry setup resolves HA camera.* stream URLs and pushes combined config to engine."""
    fake_client = FakeEngineClient()
    entry = create_mock_entry(
        subentries=[
            make_rtsp_camera_subentry("Laboratorio", "laboratorio"),
            make_ha_camera_subentry("Campainha Casa", "campainha_casa", "camera.campainha_casa"),
        ]
    )

    with patch(
        "custom_components.ha_vision.hub._resolve_ha_camera_stream",
        new=AsyncMock(return_value="rtsp://10.0.0.50:554/doorbell"),
    ):
        await setup_integration(hass, entry, fake_client)

    assert len(fake_client.pushed_configs) == 1
    pushed = fake_client.pushed_configs[0]
    cam_by_id = {c.id: c for c in pushed.cameras}
    assert set(cam_by_id) == {"laboratorio", "campainha_casa"}
    assert cam_by_id["campainha_casa"].detect_url == "rtsp://10.0.0.50:554/doorbell"

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities_naming_ws_events_controls_and_dynamic_persons(hass: HomeAssistant) -> None:
    """Verify entity IDs, WS updates, bus events, switch/button/image, and person sync."""
    fake_client = FakeEngineClient()
    fake_client.camera_images[("laboratorio", "person")] = b"\xff\xd8\xffPERSON_JPG"
    fake_client.camera_images[("laboratorio", "face")] = b"\xff\xd8\xffFACE_JPG"

    entry = create_mock_entry(subentries=[make_rtsp_camera_subentry("Laboratorio", "laboratorio")])
    await setup_integration(hass, entry, fake_client)

    # Capture HA bus events
    person_events: list[Event] = []
    face_events: list[Event] = []
    hass.bus.async_listen(EVENT_PERSON_DETECTED, person_events.append)
    hass.bus.async_listen(EVENT_FACE_RECOGNIZED, face_events.append)

    # Push initial snapshot over WS so hub marks connected=True
    await fake_client.ws_queue.put(
        {
            "type": "snapshot",
            "cameras": {
                "laboratorio": {
                    "occupancy": False,
                    "person_count": 0,
                    "status": "online",
                    "error": None,
                    "last_face": None,
                    "last_person_ts": None,
                    "last_face_ts": None,
                }
            },
        }
    )
    await hass.async_block_till_done()
    assert entry.runtime_data.hub.cameras["laboratorio"].last_person_ts is None
    assert entry.runtime_data.hub.cameras["laboratorio"].last_face_ts is None

    # Check exact compatible entity IDs
    assert hass.states.get("binary_sensor.laboratorio_person_occupancy") is not None
    assert hass.states.get("binary_sensor.laboratorio_person_occupancy").state == STATE_OFF
    assert hass.states.get("sensor.laboratorio_person_count").state == "0"
    assert hass.states.get("sensor.laboratorio_last_recognized_face") is not None
    assert hass.states.get("image.laboratorio_last_person") is not None
    assert hass.states.get("image.laboratorio_last_face") is not None
    assert hass.states.get("switch.laboratorio_detection").state == STATE_ON
    assert hass.states.get("button.laboratorio_identify") is not None
    assert hass.states.get("sensor.maxuel_last_camera") is not None

    # Push state + person_detected + face_recognized events
    await fake_client.ws_queue.put(
        {
            "type": "state",
            "camera": "laboratorio",
            "occupancy": True,
            "person_count": 2,
            "ts": 1700000100.0,
        }
    )
    await fake_client.ws_queue.put(
        {
            "type": "person_detected",
            "camera": "laboratorio",
            "count": 2,
            "ts": 1700000101.0,
        }
    )
    await fake_client.ws_queue.put(
        {
            "type": "face_recognized",
            "camera": "laboratorio",
            "person_id": "p_maxuel",
            "person": "Maxuel",
            "confidence": 0.9345,
            "known": True,
            "face_id": "f_123",
            "ts": 1700000102.0,
        }
    )
    await hass.async_block_till_done()

    assert hass.states.get("binary_sensor.laboratorio_person_occupancy").state == STATE_ON
    assert hass.states.get("sensor.laboratorio_person_count").state == "2"

    last_face_state = hass.states.get("sensor.laboratorio_last_recognized_face")
    assert last_face_state.state == "Maxuel"
    assert last_face_state.attributes["confidence"] == 0.9345
    assert last_face_state.attributes["person_id"] == "p_maxuel"
    assert last_face_state.attributes["person_entity_id"] == "person.maxuel"
    assert last_face_state.attributes["known"] is True
    assert last_face_state.attributes["face_id"] == "f_123"

    maxuel_cam = hass.states.get("sensor.maxuel_last_camera")
    assert maxuel_cam.state == "Laboratorio"
    assert maxuel_cam.attributes["camera_id"] == "laboratorio"
    assert maxuel_cam.attributes["person_entity_id"] == "person.maxuel"

    # Bus events fired with expected payloads
    assert len(person_events) == 1
    assert person_events[0].data == {"camera": "laboratorio", "count": 2, "timestamp": 1700000101.0}
    assert len(face_events) == 1
    assert face_events[0].data["person"] == "Maxuel"
    assert face_events[0].data["known"] is True

    # Image entities updated timestamps and fetch JPEG bytes
    assert entry.runtime_data.hub.cameras["laboratorio"].last_person_ts == 1700000101.0
    assert entry.runtime_data.hub.cameras["laboratorio"].last_face_ts == 1700000102.0
    assert hass.states.get("image.laboratorio_last_person").state != "unknown"
    assert hass.states.get("image.laboratorio_last_face").state != "unknown"

    # Switch toggles detection on engine
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": "switch.laboratorio_detection"},
        blocking=True,
    )
    assert ("laboratorio", False) in fake_client.enabled_calls
    assert hass.states.get("switch.laboratorio_detection").state == STATE_OFF

    # Button triggers identify
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": "button.laboratorio_identify"},
        blocking=True,
    )
    assert fake_client.identify_calls == [("laboratorio", 3.0)]

    # Camera offline makes occupancy unavailable while switch stays available
    await fake_client.ws_queue.put(
        {
            "type": "camera_status",
            "camera": "laboratorio",
            "status": "offline",
            "error": "RTSP timeout",
        }
    )
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.laboratorio_person_occupancy").state == STATE_UNAVAILABLE
    assert hass.states.get("switch.laboratorio_detection").state != STATE_UNAVAILABLE

    # Dynamic person addition via persons_changed
    fake_client.persons.append(
        Person(id="p_debora", name="Debora", person_entity_id="person.debora")
    )
    await fake_client.ws_queue.put({"type": "persons_changed"})
    await hass.async_block_till_done()
    assert hass.states.get("sensor.debora_last_camera") is not None

    # Dynamic person removal via persons_changed
    fake_client.persons = [p for p in fake_client.persons if p.id != "p_debora"]
    await fake_client.ws_queue.put({"type": "persons_changed"})
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get("sensor.debora_last_camera") is None
    assert hass.states.get("sensor.debora_last_camera") is None

    # Unload cleanly stops hub
    hub = entry.runtime_data.hub
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hub.connected is False
