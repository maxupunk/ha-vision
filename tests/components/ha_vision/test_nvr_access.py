"""Tests for the NVR login shared with the XM NVR integration."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_vision.nvr_access import XM_NVR_DOMAIN, apply_shared_credentials

from .conftest import (
    FakeEngineClient,
    create_mock_entry,
    make_rtsp_camera_subentry,
    setup_integration,
)

URL = "rtsp://192.0.2.10:554/user={}&password={}&channel=4&stream={}.sdp?real_stream"
OWN = URL.format("old", "{HA_VISION_NVR_PASSWORD}", 1)


def add_nvr(hass: HomeAssistant, password: str = "s3cret") -> MockConfigEntry:
    """Register an XM NVR entry without setting it up."""
    entry = MockConfigEntry(
        domain=XM_NVR_DOMAIN,
        data={CONF_HOST: "192.0.2.10", CONF_USERNAME: "homeassistant", CONF_PASSWORD: password},
    )
    entry.add_to_hass(hass)
    return entry


@pytest.mark.parametrize(
    "url",
    [
        OWN.replace("192.0.2.10", "192.0.2.99"),
        "rtsp://admin:pw@192.0.2.10:554/stream1",
        "",
        "rtsp://[bad",
    ],
)
async def test_unrelated_urls_are_untouched(hass: HomeAssistant, url: str) -> None:
    """Other hosts, other URL styles and invalid URLs keep their own login."""
    add_nvr(hass)
    assert apply_shared_credentials(hass, url) == url


async def test_without_nvr_entry_url_is_untouched(hass: HomeAssistant) -> None:
    """HA Vision keeps working on its own."""
    assert apply_shared_credentials(hass, OWN) == OWN


async def test_password_is_inserted_literally(hass: HomeAssistant) -> None:
    """Regex escapes in the password are not interpreted."""
    add_nvr(hass, r"a\1b")
    assert apply_shared_credentials(hass, OWN) == URL.format("homeassistant", r"a\1b", 1)


async def test_login_is_pushed_and_followed(hass: HomeAssistant) -> None:
    """Both streams use the shared login and a new password reaches the engine by itself."""
    nvr = add_nvr(hass)
    client = FakeEngineClient()
    entry = create_mock_entry(
        subentries=[
            make_rtsp_camera_subentry(
                detect_url=OWN, record_url=URL.format("old", "{HA_VISION_NVR_PASSWORD}", 0)
            )
        ]
    )
    await setup_integration(hass, entry, client)
    camera = client.pushed_configs[-1].cameras[0]
    assert camera.detect_url == URL.format("homeassistant", "s3cret", 1)
    assert camera.record_url == URL.format("homeassistant", "s3cret", 0)
    # The stored camera never receives the real password.
    assert "s3cret" not in str([dict(s.data) for s in entry.subentries.values()])

    pushes = len(client.pushed_configs)
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        hass.config_entries.async_update_entry(nvr, title="Renamed")
        await hass.async_block_till_done()
        assert len(client.pushed_configs) == pushes

        hass.config_entries.async_update_entry(nvr, data={**nvr.data, CONF_PASSWORD: "new"})
        await hass.async_block_till_done()
    assert len(client.pushed_configs) == pushes + 1
    assert client.pushed_configs[-1].cameras[0].detect_url == URL.format("homeassistant", "new", 1)

    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
