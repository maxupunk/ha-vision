"""Diagnostics support for HA Vision with automatic credential redaction."""

from __future__ import annotations

import re
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant

from .api import EngineConnectionError, EngineError
from .const import CONF_API_KEY
from .hub import HaVisionConfigEntry

TO_REDACT = {CONF_API_KEY, "password", "token", "secret"}

_URL_CREDENTIALS_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/@\s]+)@")
_PARAM_CREDENTIALS_RE = re.compile(
    r"((?i:password|passwd|pwd|pass|token|api_key|apikey))="
    r"(?!\{HA_VISION_[A-Z0-9_]+\}(?:[&\s;?]|$))[^&\s;?]+"
)


def redact_url_credentials(value: Any) -> Any:
    """Recursively redact embedded URL user:pass and query/path credentials."""
    if isinstance(value, str):
        redacted = _URL_CREDENTIALS_RE.sub(rf"\1{REDACTED}@", value)
        return _PARAM_CREDENTIALS_RE.sub(r"\1=***", redacted)
    if isinstance(value, dict):
        return {key: redact_url_credentials(val) for key, val in value.items()}
    if isinstance(value, list):
        return [redact_url_credentials(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_url_credentials(item) for item in value)
    return value


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: HaVisionConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a HA Vision config entry with secrets redacted."""
    runtime_data = entry.runtime_data
    hub = runtime_data.hub

    engine_health: dict[str, Any] | None = None
    try:
        engine_health = await runtime_data.client.health()
    except (EngineConnectionError, EngineError):
        engine_health = None

    subentries_payload = {
        subentry_id: {
            "subentry_type": subentry.subentry_type,
            "title": subentry.title,
            "unique_id": subentry.unique_id,
            "data": dict(subentry.data),
        }
        for subentry_id, subentry in entry.subentries.items()
    }

    raw: dict[str, Any] = {
        "entry": {
            "entry_id": entry.entry_id,
            "title": entry.title,
            "data": dict(entry.data),
            "options": dict(entry.options),
            "subentries": subentries_payload,
        },
        "hub": {
            "connected": hub.connected,
            "cameras": {cam_id: state.to_dict() for cam_id, state in hub.cameras.items()},
            "persons_count": len(hub.persons),
            "person_last_camera": dict(hub.person_last_camera),
        },
        "engine_health": engine_health,
    }

    redacted = async_redact_data(raw, TO_REDACT)
    return redact_url_credentials(redacted)
