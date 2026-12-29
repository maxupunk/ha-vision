"""Share the NVR login stored in the XM NVR integration with HA Vision streams.

The XM NVR config entry is the single source of truth: when a camera URL points to the same
host and carries XMEye-style ``user=...&password=...`` credentials, they are replaced by the
ones of that entry. URLs of any other device, or without a matching entry, are left untouched.
"""

from __future__ import annotations

from collections.abc import Callable
import re
from urllib.parse import urlsplit

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

XM_NVR_DOMAIN = "xm_nvr"

_XM_CREDENTIALS_RE = re.compile(r"\buser=[^&]*&password=[^&]*")


@callback
def apply_shared_credentials(hass: HomeAssistant, url: str) -> str:
    """Return *url* using the login of the XM NVR entry that owns its host, if any."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return url
    if not host:
        return url
    entry = next(
        (
            entry
            for entry in hass.config_entries.async_entries(XM_NVR_DOMAIN, include_disabled=False)
            if str(entry.data.get(CONF_HOST, "")).lower() == host
        ),
        None,
    )
    if entry is None:
        return url
    login = f"user={entry.data[CONF_USERNAME]}&password={entry.data[CONF_PASSWORD]}"
    return _XM_CREDENTIALS_RE.sub(lambda _: login, url, count=1)


@callback
def async_track_shared_credentials(
    hass: HomeAssistant, action: Callable[[], None]
) -> Callable[[], None]:
    """Call *action* whenever an XM NVR entry is added, updated or removed."""

    @callback
    def _changed(_change: ConfigEntryChange, entry: ConfigEntry) -> None:
        if entry.domain == XM_NVR_DOMAIN:
            action()

    return async_dispatcher_connect(hass, SIGNAL_CONFIG_ENTRY_CHANGED, _changed)
