"""Tests for HA Vision config flow, options flow, and camera subentry flow."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.ha_vision.api import EngineConnectionError, EngineError
from custom_components.ha_vision.const import (
    CONF_API_KEY,
    CONF_CAMERA_ENTITY_ID,
    CONF_CAMERA_ID,
    CONF_DETECT_URL,
    CONF_DEVICE,
    CONF_FPS,
    CONF_HWACCEL,
    CONF_MAX_MOTION,
    CONF_MAX_PITCH,
    CONF_MIN_DET_SCORE,
    CONF_MIN_SHARPNESS,
    CONF_RECOGNITION_THRESHOLD,
    CONF_RECORD_URL,
    CONF_SOURCE_TYPE,
    DOMAIN,
    SOURCE_TYPE_HA_CAMERA,
    SOURCE_TYPE_RTSP,
    SUBENTRY_TYPE_CAMERA,
)
from custom_components.ha_vision.models import EngineConfig, VisionSettings

from .conftest import FakeEngineClient, create_mock_entry, setup_integration


async def test_user_flow_success_and_duplicate_abort(hass: HomeAssistant) -> None:
    """Test creating a hub entry and preventing duplicates."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with (
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.health",
            new=AsyncMock(return_value={"status": "ok"}),
        ),
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.get_config",
            new=AsyncMock(return_value=EngineConfig()),
        ),
        patch("custom_components.ha_vision.async_setup_entry", return_value=True),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "10.0.0.200", CONF_PORT: 8765, CONF_API_KEY: "my-key"},
        )
        await hass.async_block_till_done()

    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert result2["title"] == "HA Vision (10.0.0.200:8765)"
    assert result2["data"] == {
        CONF_HOST: "10.0.0.200",
        CONF_PORT: 8765,
        CONF_API_KEY: "my-key",
    }

    # Duplicate host:port aborts
    dup = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with (
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.health",
            new=AsyncMock(return_value={"status": "ok"}),
        ),
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.get_config",
            new=AsyncMock(return_value=EngineConfig()),
        ),
    ):
        dup2 = await hass.config_entries.flow.async_configure(
            dup["flow_id"],
            {CONF_HOST: "10.0.0.200", CONF_PORT: 8765, CONF_API_KEY: ""},
        )
    assert dup2["type"] is FlowResultType.ABORT
    assert dup2["reason"] == "already_configured"


async def test_user_flow_connection_and_auth_errors(hass: HomeAssistant) -> None:
    """Test error handling for unreachable engine and invalid API key."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )

    with patch(
        "custom_components.ha_vision.config_flow.EngineClient.health",
        new=AsyncMock(side_effect=EngineConnectionError("timeout")),
    ):
        err_conn = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "10.0.0.200", CONF_PORT: 8765, CONF_API_KEY: ""},
        )
    assert err_conn["type"] is FlowResultType.FORM
    assert err_conn["errors"] == {"base": "cannot_connect"}

    with (
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.health",
            new=AsyncMock(return_value={"status": "ok"}),
        ),
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.get_config",
            new=AsyncMock(side_effect=EngineError("Unauthorized", status=401)),
        ),
    ):
        err_auth = await hass.config_entries.flow.async_configure(
            err_conn["flow_id"],
            {CONF_HOST: "10.0.0.200", CONF_PORT: 8765, CONF_API_KEY: "bad"},
        )
    assert err_auth["type"] is FlowResultType.FORM
    assert err_auth["errors"] == {"base": "invalid_auth"}


async def test_reconfigure_flow(hass: HomeAssistant) -> None:
    """Test reconfigure preserves blank API key, updates explicit key, and reloads once."""
    entry = create_mock_entry(api_key="existing-secret-key", subentries=[])
    fake_client = FakeEngineClient()
    await setup_integration(hass, entry, fake_client)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    # Stored API key must NOT be echoed back as form default
    api_key_marker = next(k for k in result["data_schema"].schema if k.schema == CONF_API_KEY)
    assert api_key_marker.default() == ""

    # 1. Submitting with blank API key preserves existing key and triggers a single reload
    with (
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.health",
            new=AsyncMock(return_value={"status": "ok"}),
        ),
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.get_config",
            new=AsyncMock(return_value=EngineConfig()),
        ),
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
        patch.object(
            hass.config_entries,
            "async_reload",
            wraps=hass.config_entries.async_reload,
        ) as mock_reload,
    ):
        result2 = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_HOST: "10.0.0.201", CONF_PORT: 9000, CONF_API_KEY: ""},
        )
        await hass.async_block_till_done()

    assert result2["type"] is FlowResultType.ABORT
    assert result2["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "10.0.0.201"
    assert entry.data[CONF_PORT] == 9000
    assert entry.data[CONF_API_KEY] == "existing-secret-key"
    assert mock_reload.call_count == 1

    # 2. Submitting an explicit new API key updates it and reloads once
    result3 = await entry.start_reconfigure_flow(hass)
    with (
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.health",
            new=AsyncMock(return_value={"status": "ok"}),
        ),
        patch(
            "custom_components.ha_vision.config_flow.EngineClient.get_config",
            new=AsyncMock(return_value=EngineConfig()),
        ),
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
        patch.object(
            hass.config_entries,
            "async_reload",
            wraps=hass.config_entries.async_reload,
        ) as mock_reload2,
    ):
        result4 = await hass.config_entries.flow.async_configure(
            result3["flow_id"],
            {CONF_HOST: "10.0.0.202", CONF_PORT: 9001, CONF_API_KEY: "new-key"},
        )
        await hass.async_block_till_done()

    assert result4["type"] is FlowResultType.ABORT
    assert result4["reason"] == "reconfigure_successful"
    assert entry.data[CONF_HOST] == "10.0.0.202"
    assert entry.data[CONF_PORT] == 9001
    assert entry.data[CONF_API_KEY] == "new-key"
    assert mock_reload2.call_count == 1


async def test_options_flow(hass: HomeAssistant) -> None:
    """Test editing global VisionSettings (including max_pitch and defaults) via OptionsFlow."""
    defaults = VisionSettings()
    assert defaults.max_motion == 0.05
    assert defaults.min_det_score == 0.78
    assert defaults.min_sharpness == 80.0
    assert defaults.max_pitch == 0.32

    entry = create_mock_entry(subentries=[])
    fake_client = FakeEngineClient()
    await setup_integration(hass, entry, fake_client)

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        result2 = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_RECOGNITION_THRESHOLD: 0.55,
                CONF_MIN_SHARPNESS: 85.0,
                CONF_MAX_MOTION: 0.04,
                CONF_MAX_PITCH: 0.24,
                CONF_MIN_DET_SCORE: 0.80,
                CONF_DEVICE: "GPU",
                CONF_HWACCEL: "vaapi",
            },
        )
        await hass.async_block_till_done()

    assert result2["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_RECOGNITION_THRESHOLD] == 0.55
    assert entry.options[CONF_MIN_SHARPNESS] == 85.0
    assert entry.options[CONF_MAX_MOTION] == 0.04
    assert entry.options[CONF_MAX_PITCH] == 0.24
    assert entry.options[CONF_MIN_DET_SCORE] == 0.80
    assert entry.options[CONF_DEVICE] == "GPU"
    assert entry.options[CONF_HWACCEL] == "vaapi"


async def test_camera_subentry_add_rtsp_ha_camera_and_reconfigure(hass: HomeAssistant) -> None:
    """Test adding RTSP and HA camera subentries and reconfiguring an existing camera."""
    entry = create_mock_entry(subentries=[])
    fake_client = FakeEngineClient()
    await setup_integration(hass, entry, fake_client)

    # 1. Add RTSP camera subentry
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        res = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_CAMERA),
            context={"source": config_entries.SOURCE_USER},
        )
        assert res["type"] is FlowResultType.FORM
        assert res["step_id"] == "user"

        res = await hass.config_entries.subentries.async_configure(
            res["flow_id"],
            {CONF_NAME: "Recepção Assistência", CONF_SOURCE_TYPE: SOURCE_TYPE_RTSP},
        )
        assert res["type"] is FlowResultType.FORM
        assert res["step_id"] == "rtsp"

        # Invalid URL validation error
        res_err = await hass.config_entries.subentries.async_configure(
            res["flow_id"],
            {CONF_NAME: "Recepção Assistência", CONF_DETECT_URL: "not-a-url"},
        )
        assert res_err["type"] is FlowResultType.FORM
        assert res_err["errors"][CONF_DETECT_URL] == "invalid_url"

        # Valid RTSP submission
        res_done = await hass.config_entries.subentries.async_configure(
            res_err["flow_id"],
            {
                CONF_NAME: "Recepção Assistência",
                CONF_DETECT_URL: "rtsp://10.0.0.10:554/ch2_sub",
                CONF_RECORD_URL: "rtsp://10.0.0.10:554/ch2_main",
                CONF_FPS: 4.0,
            },
        )
        await hass.async_block_till_done()

    assert res_done["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.subentries) == 1
    rtsp_sub = next(iter(entry.subentries.values()))
    assert rtsp_sub.data[CONF_CAMERA_ID] == "recepcao_assistencia"
    assert rtsp_sub.data[CONF_FPS] == 4.0

    # 2. Duplicate camera name rejected
    dup_flow = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_CAMERA),
        context={"source": config_entries.SOURCE_USER},
    )
    dup_res = await hass.config_entries.subentries.async_configure(
        dup_flow["flow_id"],
        {CONF_NAME: "Recepção Assistência", CONF_SOURCE_TYPE: SOURCE_TYPE_RTSP},
    )
    assert dup_res["type"] is FlowResultType.FORM
    assert dup_res["errors"] == {"base": "duplicate_camera"}

    # 3. Add HA camera entity subentry
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        ha_cam = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_CAMERA),
            context={"source": config_entries.SOURCE_USER},
        )
        ha_cam = await hass.config_entries.subentries.async_configure(
            ha_cam["flow_id"],
            {CONF_NAME: "Campainha Casa", CONF_SOURCE_TYPE: SOURCE_TYPE_HA_CAMERA},
        )
        assert ha_cam["step_id"] == "ha_camera"

        ha_cam_done = await hass.config_entries.subentries.async_configure(
            ha_cam["flow_id"],
            {CONF_NAME: "Campainha Casa", CONF_CAMERA_ENTITY_ID: "camera.campainha_casa"},
        )
        await hass.async_block_till_done()

    assert ha_cam_done["type"] is FlowResultType.CREATE_ENTRY
    assert len(entry.subentries) == 2

    # 4. Reconfigure existing RTSP camera subentry
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        rec = await entry.start_subentry_reconfigure_flow(hass, rtsp_sub.subentry_id)
        assert rec["type"] is FlowResultType.FORM
        assert rec["step_id"] == "rtsp"

        rec_done = await hass.config_entries.subentries.async_configure(
            rec["flow_id"],
            {
                CONF_NAME: "Recepção Principal",
                CONF_DETECT_URL: "rtsp://10.0.0.10:554/ch2_sub_v2",
                CONF_FPS: 5.0,
            },
        )
        await hass.async_block_till_done()

    assert rec_done["type"] is FlowResultType.ABORT
    assert rec_done["reason"] == "reconfigure_successful"
    updated_sub = entry.subentries[rtsp_sub.subentry_id]
    assert updated_sub.title == "Recepção Principal"
    # Stable camera_id preserved across rename!
    assert updated_sub.data[CONF_CAMERA_ID] == "recepcao_assistencia"
    assert updated_sub.data[CONF_FPS] == 5.0


async def test_camera_subentry_accepts_env_placeholder_rtsp_urls(hass: HomeAssistant) -> None:
    """Verify _is_valid_stream_url and camera subentry flow accept {HA_VISION_*} URLs."""
    from custom_components.ha_vision.config_flow import _is_valid_stream_url

    detect_placeholder = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    record_placeholder = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=0.sdp?real_stream"
    )
    assert _is_valid_stream_url(detect_placeholder) is True
    assert _is_valid_stream_url(record_placeholder) is True

    entry = create_mock_entry(subentries=[])
    fake_client = FakeEngineClient()
    await setup_integration(hass, entry, fake_client)

    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        res = await hass.config_entries.subentries.async_init(
            (entry.entry_id, SUBENTRY_TYPE_CAMERA),
            context={"source": config_entries.SOURCE_USER},
        )
        res = await hass.config_entries.subentries.async_configure(
            res["flow_id"],
            {CONF_NAME: "NVR Canal 2", CONF_SOURCE_TYPE: SOURCE_TYPE_RTSP},
        )
        assert res["step_id"] == "rtsp"

        res_done = await hass.config_entries.subentries.async_configure(
            res["flow_id"],
            {
                CONF_NAME: "NVR Canal 2",
                CONF_DETECT_URL: detect_placeholder,
                CONF_RECORD_URL: record_placeholder,
            },
        )
        await hass.async_block_till_done()

    assert res_done["type"] is FlowResultType.CREATE_ENTRY
    sub = next(iter(entry.subentries.values()))
    assert sub.data[CONF_DETECT_URL] == detect_placeholder
    assert sub.data[CONF_RECORD_URL] == record_placeholder


def test_build_camera_subentry_validation_and_translations() -> None:
    """Validate camera.* prefix check, invalid_source_type, and translation completeness."""
    import json
    from pathlib import Path

    from custom_components.ha_vision.config_flow import build_camera_subentry_data

    entry = create_mock_entry(subentries=[])

    # Non-camera entity ID rejected
    _, _, errs = build_camera_subentry_data(
        entry,
        name="Sensor Wrong",
        source_type=SOURCE_TYPE_HA_CAMERA,
        user_input={CONF_CAMERA_ENTITY_ID: "sensor.living_room"},
    )
    assert errs == {CONF_CAMERA_ENTITY_ID: "missing_camera_entity"}

    # Bare "camera." prefix rejected
    _, _, errs2 = build_camera_subentry_data(
        entry,
        name="Empty Camera",
        source_type=SOURCE_TYPE_HA_CAMERA,
        user_input={CONF_CAMERA_ENTITY_ID: "camera."},
    )
    assert errs2 == {CONF_CAMERA_ENTITY_ID: "missing_camera_entity"}

    # Invalid source type rejected
    _, _, errs3 = build_camera_subentry_data(
        entry,
        name="Unknown Source",
        source_type="ftp",
        user_input={},
    )
    assert errs3 == {CONF_SOURCE_TYPE: "invalid_source_type"}

    # Translation files contain invalid_source_type and invalid_image
    base = Path("custom_components/ha_vision")
    for rel in ("strings.json", "translations/en.json", "translations/pt-BR.json"):
        payload = json.loads((base / rel).read_text(encoding="utf-8"))
        assert "invalid_source_type" in payload["config_subentries"]["camera"]["error"]
        assert "invalid_image" in payload["exceptions"]
