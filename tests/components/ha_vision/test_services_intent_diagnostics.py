"""Tests for HA Vision services, Assist intent, and diagnostics redaction."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, device_registry as dr, intent
import pytest

from custom_components.ha_vision.const import (
    DOMAIN,
    INTENT_WHO_IS_THERE,
    SERVICE_CAPTURE_SAMPLE,
    SERVICE_IDENTIFY,
)
from custom_components.ha_vision.diagnostics import async_get_config_entry_diagnostics
from custom_components.ha_vision.entity import camera_device_identifier
from custom_components.ha_vision.intent import async_setup_intents
from custom_components.ha_vision.models import IdentifyResult

from .conftest import (
    FakeEngineClient,
    create_mock_entry,
    make_rtsp_camera_subentry,
    setup_integration,
)


async def test_services_identify_and_capture_sample(hass: HomeAssistant) -> None:
    """Test ha_vision.identify response and ha_vision.capture_sample service."""
    fake_client = FakeEngineClient()
    entry = create_mock_entry(
        subentries=[make_rtsp_camera_subentry("Recepção", "recepcao_assistencia")]
    )
    await setup_integration(hass, entry, fake_client)

    # Verify HA intent-platform auto-discovery hook exists and is idempotent
    await async_setup_intents(hass)
    await async_setup_intents(hass)

    # Identify by camera name
    resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_IDENTIFY,
        {"camera": "Recepção", "duration_s": 2.5},
        blocking=True,
        return_response=True,
    )
    assert resp["camera_id"] == "recepcao_assistencia"
    assert resp["camera_name"] == "Recepção"
    assert len(resp["results"]) == 1
    assert resp["results"][0]["person"] == "Maxuel"
    assert fake_client.identify_calls == [("recepcao_assistencia", 2.5)]

    # Identify by target entity_id
    resp2 = await hass.services.async_call(
        DOMAIN,
        SERVICE_IDENTIFY,
        {"entity_id": "binary_sensor.recepcao_person_occupancy"},
        blocking=True,
        return_response=True,
    )
    assert resp2["camera_id"] == "recepcao_assistencia"

    # Capture sample by person name
    sample_resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_CAPTURE_SAMPLE,
        {"camera": "recepcao_assistencia", "person": "Maxuel", "duration_s": 4.0},
        blocking=True,
        return_response=True,
    )
    assert sample_resp["id"] == "s_captured_1"
    assert fake_client.capture_calls == [("recepcao_assistencia", "p_maxuel", 4.0)]

    # Unknown camera raises ServiceValidationError
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_IDENTIFY,
            {"camera": "inexistente"},
            blocking=True,
            return_response=True,
        )

    # Unknown person raises ServiceValidationError
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_CAPTURE_SAMPLE,
            {"camera": "recepcao_assistencia", "person": "Desconhecido"},
            blocking=True,
        )

    await hass.config_entries.async_unload(entry.entry_id)


async def test_assist_intent_pt_br_en_and_area_matching(hass: HomeAssistant) -> None:
    """Test HaVisionWhoIsThere intent in pt-BR and English including HA area matching."""
    fake_client = FakeEngineClient()
    entry = create_mock_entry(
        subentries=[make_rtsp_camera_subentry("Recepção", "recepcao_assistencia")]
    )
    await setup_integration(hass, entry, fake_client)

    # Verify HA intent-platform auto-discovery hook exists and is idempotent
    await async_setup_intents(hass)
    await async_setup_intents(hass)

    # Assign camera device to HA Area "Entrada"
    area_reg = ar.async_get(hass)
    area = area_reg.async_create("Entrada")
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_device_by_identifier(
        camera_device_identifier(entry.entry_id, "recepcao_assistencia"),
        entry.entry_id,
    )
    assert device is not None
    dev_reg.async_update_device(device.id, area_id=area.id)

    # 1. pt-BR single known person (resolved by HA Area name!)
    res = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "Entrada"}},
        language="pt-BR",
    )
    assert res.speech["plain"]["speech"] == "Estou vendo Maxuel na Recepção (92%)."

    # 2. pt-BR multiple known persons
    fake_client.identify_results = [
        IdentifyResult(person_id="p1", person="Maxuel", confidence=0.92, known=True),
        IdentifyResult(person_id="p2", person="Debora", confidence=0.88, known=True),
    ]
    res_multi = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "recepcao"}},
        language="pt-BR",
    )
    assert res_multi.speech["plain"]["speech"] == "Estou vendo Maxuel e Debora na Recepção."

    # 3. pt-BR unknown person only
    fake_client.identify_results = [
        IdentifyResult(person_id=None, person=None, confidence=0.30, known=False)
    ]
    res_unk = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "Recepção"}},
        language="pt-BR",
    )
    assert res_unk.speech["plain"]["speech"] == "Há uma pessoa desconhecida na Recepção."

    # 4. pt-BR nobody
    fake_client.identify_results = []
    res_none = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "Recepção"}},
        language="pt-BR",
    )
    assert res_none.speech["plain"]["speech"] == "Não reconheço ninguém na Recepção no momento."

    # 5. English single person
    fake_client.identify_results = [
        IdentifyResult(person_id="p1", person="Maxuel", confidence=0.91, known=True)
    ]
    res_en = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "Recepção"}},
        language="en",
    )
    assert res_en.speech["plain"]["speech"] == "I see Maxuel at Recepção (91%)."

    # 6. Unknown camera
    res_missing = await intent.async_handle(
        hass,
        "test",
        INTENT_WHO_IS_THERE,
        {"camera": {"value": "Garagem"}},
        language="pt-BR",
    )
    assert res_missing.speech["plain"]["speech"] == "Não encontrei a câmera Garagem."

    await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_redacts_api_key_and_rtsp_credentials(hass: HomeAssistant) -> None:
    """Diagnostics must redact api_key and RTSP user:pass credentials."""
    fake_client = FakeEngineClient()
    entry = create_mock_entry(
        api_key="top-secret-key-999",
        subentries=[
            make_rtsp_camera_subentry(
                name="Laboratorio",
                camera_id="laboratorio",
                detect_url="rtsp://admin:MyP4ss!@10.0.0.10:554/cam4_sub",
                record_url="rtsp://admin:MyP4ss!@10.0.0.10:554/cam4_main",
            )
        ],
    )
    await setup_integration(hass, entry, fake_client)

    diag = await async_get_config_entry_diagnostics(hass, entry)
    serialized = str(diag)
    assert "top-secret-key-999" not in serialized
    assert "MyP4ss!" not in serialized
    assert "admin:" not in serialized
    assert diag["entry"]["data"]["api_key"] == "**REDACTED**"

    sub_data = next(iter(diag["entry"]["subentries"].values()))["data"]
    assert sub_data["detect_url"] == "rtsp://**REDACTED**@10.0.0.10:554/cam4_sub"
    assert sub_data["record_url"] == "rtsp://**REDACTED**@10.0.0.10:554/cam4_main"
    assert diag["engine_health"]["status"] == "ok"

    await hass.config_entries.async_unload(entry.entry_id)


async def test_diagnostics_redacts_query_path_credentials(hass: HomeAssistant) -> None:
    """Diagnostics must redact query/path credentials while preserving placeholders."""
    fake_client = FakeEngineClient()
    nvr_url = (
        "rtsp://10.0.0.10:554/user=teste&password=SECRET&channel=2&stream=1.sdp?real_stream"
    )
    token_url = "rtsp://10.0.0.10:554/stream?token=TOK999&api_key=KEY888&channel=1"
    placeholder_url = (
        "rtsp://10.0.0.10:554/user=teste&password={HA_VISION_NVR_PASSWORD}"
        "&channel=2&stream=1.sdp?real_stream"
    )
    entry = create_mock_entry(
        api_key="top-secret-key-999",
        subentries=[
            make_rtsp_camera_subentry(
                name="NVR",
                camera_id="nvr_ch2",
                detect_url=nvr_url,
                record_url=token_url,
            ),
            make_rtsp_camera_subentry(
                name="NVR Placeholder",
                camera_id="nvr_placeholder",
                detect_url=placeholder_url,
                record_url=placeholder_url,
            ),
        ],
    )
    await setup_integration(hass, entry, fake_client)

    diag = await async_get_config_entry_diagnostics(hass, entry)
    serialized = str(diag)
    assert "SECRET" not in serialized
    assert "TOK999" not in serialized
    assert "KEY888" not in serialized

    subs_by_cam = {
        sub["data"]["camera_id"]: sub["data"]
        for sub in diag["entry"]["subentries"].values()
    }
    assert (
        subs_by_cam["nvr_ch2"]["detect_url"]
        == "rtsp://10.0.0.10:554/user=teste&password=***&channel=2&stream=1.sdp?real_stream"
    )
    assert (
        subs_by_cam["nvr_ch2"]["record_url"]
        == "rtsp://10.0.0.10:554/stream?token=***&api_key=***&channel=1"
    )
    assert subs_by_cam["nvr_placeholder"]["detect_url"] == placeholder_url
    assert subs_by_cam["nvr_placeholder"]["record_url"] == placeholder_url

    await hass.config_entries.async_unload(entry.entry_id)
