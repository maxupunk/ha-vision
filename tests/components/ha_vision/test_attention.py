"""Gaze detection: switch, engine configuration and bus event."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
import pytest
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.ha_vision.api import EngineConnectionError
from custom_components.ha_vision.const import CONF_ATTENTION, EVENT_ATTENTION

from .conftest import FakeEngineClient, create_mock_entry, setup_integration

ENTITY_ID = "switch.laboratorio_gaze_detection"


async def test_switch_pushes_option_without_reloading(hass: HomeAssistant) -> None:
    client = FakeEngineClient()
    entry = await setup_integration(hass, create_mock_entry(), client)
    await client.ws_queue.put({"type": "snapshot", "cameras": {"laboratorio": {}}})
    await hass.async_block_till_done()
    assert hass.states.get(ENTITY_ID).state == "off"
    assert client.pushed_configs[-1].cameras[0].attention is False

    async def turn(service: str) -> None:
        await hass.services.async_call("switch", service, {"entity_id": ENTITY_ID}, blocking=True)
        await hass.async_block_till_done()

    with patch.object(hass.config_entries, "async_reload", AsyncMock()) as reload:
        await turn("turn_on")
        assert hass.states.get(ENTITY_ID).state == "on"
        assert client.pushed_configs[-1].cameras[0].attention is True

        with (
            patch.object(client, "put_config", side_effect=EngineConnectionError("down")),
            pytest.raises(HomeAssistantError),
        ):
            await turn("turn_off")
        await hass.async_block_till_done()
        assert next(iter(entry.subentries.values())).data[CONF_ATTENTION] is True
        reload.assert_not_called()

    events = async_capture_events(hass, EVENT_ATTENTION)
    await client.ws_queue.put(
        {
            "type": "attention",
            "camera": "laboratorio",
            "person_id": "p1",
            "person": "Ana",
            "confidence": 0.8,
            "ts": 5.0,
        }
    )
    await hass.async_block_till_done()
    assert events[0].data == {
        "camera": "laboratorio",
        "person_id": "p1",
        "person": "Ana",
        "confidence": 0.8,
        "timestamp": 5.0,
    }
    await hass.config_entries.async_unload(entry.entry_id)
