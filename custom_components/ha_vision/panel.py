"""Native Home Assistant sidebar panel registration for HA Vision."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components import panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from .const import DOMAIN, VERSION
from .http import HaVisionImageView, HaVisionSampleUploadView

STATIC_URL_PATH = "/ha_vision_static"
PANEL_URL_PATH = "ha-vision"
PANEL_WEBCOMPONENT_NAME = "ha-vision-panel"
PANEL_TITLE = "HA Vision"
PANEL_ICON = "mdi:face-recognition"
_PANEL_REGISTERED_KEY = f"{DOMAIN}_panel_registered"


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Register static assets, HTTP views, and the native HA Vision sidebar panel.

    Idempotent: calling this function more than once on the same ``hass``
    instance is a safe no-op.
    """
    if hass.data.get(_PANEL_REGISTERED_KEY):
        return

    frontend_dir = Path(__file__).parent / "frontend"

    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                STATIC_URL_PATH,
                str(frontend_dir),
                cache_headers=False,
            )
        ]
    )

    hass.http.register_view(HaVisionImageView())
    hass.http.register_view(HaVisionSampleUploadView())

    await panel_custom.async_register_panel(
        hass,
        webcomponent_name=PANEL_WEBCOMPONENT_NAME,
        frontend_url_path=PANEL_URL_PATH,
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        module_url=f"{STATIC_URL_PATH}/ha-vision-panel.js?v={VERSION}",
        require_admin=True,
    )

    hass.data[_PANEL_REGISTERED_KEY] = True
