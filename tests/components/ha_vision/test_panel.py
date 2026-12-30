"""Tests for HA Vision native sidebar panel registration."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.components import frontend
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ha_vision.const import VERSION
from custom_components.ha_vision.panel import (
    PANEL_ICON,
    PANEL_TITLE,
    PANEL_URL_PATH,
    PANEL_WEBCOMPONENT_NAME,
    STATIC_URL_PATH,
    async_setup_panel,
)


async def test_async_setup_panel_registers_panel_and_static_assets(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test panel registration, static JS serving, and admin requirement."""
    assert await async_setup_component(hass, "frontend", {})
    await async_setup_panel(hass)

    panels = hass.data[frontend.DATA_PANELS]
    assert PANEL_URL_PATH in panels
    panel = panels[PANEL_URL_PATH]
    assert panel.sidebar_title == PANEL_TITLE
    assert panel.sidebar_icon == PANEL_ICON
    assert panel.require_admin is True
    custom_cfg = panel.config["_panel_custom"]
    assert custom_cfg["name"] == PANEL_WEBCOMPONENT_NAME
    # The panel address uses VERSION to refresh browser caches: it must follow the release.
    integration = await async_get_integration(hass, "ha_vision")
    assert integration.version == VERSION
    assert custom_cfg["module_url"] == f"{STATIC_URL_PATH}/ha-vision-panel.js?v={VERSION}"

    # Verify static JS module is served by Home Assistant HTTP server
    client = await hass_client()
    resp = await client.get(f"{STATIC_URL_PATH}/ha-vision-panel.js")
    assert resp.status == 200
    body = await resp.text()
    assert "HaVisionPanel" in body
    assert "_patchCamerasDom" in body
    assert "_imgUrlCache" in body
    assert 'customElements.define("ha-vision-panel"' in body


async def test_async_setup_panel_is_idempotent(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test calling async_setup_panel twice is a safe no-op."""
    assert await async_setup_component(hass, "frontend", {})
    await async_setup_panel(hass)

    with (
        patch.object(
            hass.http,
            "async_register_static_paths",
            wraps=hass.http.async_register_static_paths,
        ) as mock_static,
        patch(
            "custom_components.ha_vision.panel.panel_custom.async_register_panel"
        ) as mock_register_panel,
    ):
        await async_setup_panel(hass)
        mock_static.assert_not_called()
        mock_register_panel.assert_not_called()
