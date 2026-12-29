"""The HA Vision Home Assistant integration."""

from __future__ import annotations

import logging

from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import EngineClient, EngineConnectionError, EngineError
from .const import CONF_API_KEY, DEFAULT_PORT, DOMAIN, PLATFORMS
from .hub import (
    HaVisionConfigEntry,
    HaVisionHub,
    HaVisionRuntimeData,
    consume_reload_suppression,
)
from .intent import async_register_intents
from .services import async_register_services

_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

__all__ = [
    "HaVisionConfigEntry",
    "HaVisionRuntimeData",
    "async_setup",
    "async_setup_entry",
    "async_unload_entry",
]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up domain-wide services, Assist intents, WebSocket API, and panel."""
    from .panel import async_setup_panel  # noqa: PLC0415
    from .websocket_api import async_register_commands  # noqa: PLC0415

    async_register_services(hass)
    async_register_intents(hass)
    async_register_commands(hass)
    await async_setup_panel(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HaVisionConfigEntry) -> bool:
    """Set up HA Vision from a config entry."""
    client = EngineClient(
        async_get_clientsession(hass),
        host=entry.data[CONF_HOST],
        port=int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        api_key=entry.data.get(CONF_API_KEY),
    )

    try:
        await client.health()
    except (EngineConnectionError, EngineError) as err:
        raise ConfigEntryNotReady(
            f"HA Vision engine at {client.base_url} is not ready: {err}"
        ) from err

    hub = HaVisionHub(hass, entry, client)

    try:
        await hub.async_push_config()
    except (EngineConnectionError, EngineError) as err:
        raise ConfigEntryNotReady(
            f"Failed to push configuration to HA Vision engine: {err}"
        ) from err

    entry.runtime_data = HaVisionRuntimeData(client=client, hub=hub)

    await hub.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    hub.async_track_shared_credentials()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: HaVisionConfigEntry) -> None:
    """Reload entry when options or camera subentries change."""
    if consume_reload_suppression(hass, entry.entry_id):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: HaVisionConfigEntry) -> bool:
    """Unload a HA Vision config entry and stop the WS hub."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    await entry.runtime_data.hub.async_stop()
    return unload_ok
