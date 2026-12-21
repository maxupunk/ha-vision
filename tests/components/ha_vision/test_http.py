"""Tests for HA Vision HTTP image proxy and sample upload views."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.ha_vision.api import EngineConnectionError, EngineError
from custom_components.ha_vision.const import DOMAIN
from custom_components.ha_vision.http import (
    MAX_UPLOAD_BYTES,
    HaVisionImageView,
    HaVisionSampleUploadView,
    extract_image_id,
    sign_image_url,
)
from custom_components.ha_vision.hub import HaVisionHub, HaVisionRuntimeData
from custom_components.ha_vision.models import FaceSample

FAKE_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIFfake-jpeg-data\xff\xd9"


def _attach_mock_entry(hass: HomeAssistant) -> tuple[MockConfigEntry, MagicMock]:
    """Register a MockConfigEntry with a mocked EngineClient and HaVisionHub."""
    client = MagicMock()
    client.get_image = AsyncMock(return_value=FAKE_JPEG)
    client.get_camera_image = AsyncMock(return_value=FAKE_JPEG)
    client.upload_sample = AsyncMock(
        return_value=FaceSample(
            id="samp-1",
            person_id="p-1",
            source="upload",
            quality={"sharpness": 120.0, "size": 140},
            created_at="2026-12-20T22:00:00Z",
            image_url="/api/images/sample/samp-1.jpg",
        )
    )
    entry = MockConfigEntry(domain=DOMAIN, title="HA Vision", data={"host": "127.0.0.1"})
    entry.add_to_hass(hass)
    hub = HaVisionHub(hass, entry, client)
    entry.runtime_data = HaVisionRuntimeData(client=client, hub=hub)
    return entry, client


async def _register_views(hass: HomeAssistant) -> None:
    """Initialize HTTP component if needed and register HA Vision HTTP views."""
    if hass.http is None:
        assert await async_setup_component(hass, "http", {})
    hass.http.register_view(HaVisionImageView())
    hass.http.register_view(HaVisionSampleUploadView())


@pytest.mark.parametrize(
    ("kind", "item_id", "expected_method", "expected_args", "expected_cache"),
    [
        ("face", "face-1", "get_image", ("face", "face-1"), "private, max-age=60"),
        ("sample", "samp-1", "get_image", ("sample", "samp-1"), "private, max-age=60"),
        ("snapshot", "snap-1", "get_image", ("snapshot", "snap-1"), "private, max-age=60"),
        (
            "camera_person",
            "laboratorio",
            "get_camera_image",
            ("laboratorio", "person"),
            "private, max-age=60",
        ),
        (
            "camera_face",
            "laboratorio",
            "get_camera_image",
            ("laboratorio", "face"),
            "private, max-age=60",
        ),
        (
            "camera_snapshot",
            "laboratorio",
            "get_camera_image",
            ("laboratorio", "snapshot"),
            "no-store",
        ),
    ],
)
async def test_image_proxy_signed_url_success(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
    kind: str,
    item_id: str,
    expected_method: str,
    expected_args: tuple[str, str],
    expected_cache: str,
) -> None:
    """Signed image URLs work without Authorization headers (for browser <img> tags)."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)

    http_client = await hass_client_no_auth()
    signed_url = sign_image_url(hass, entry.entry_id, kind, item_id)
    assert "authSig=" in signed_url

    resp = await http_client.get(signed_url)
    assert resp.status == 200
    assert resp.content_type == "image/jpeg"
    assert resp.headers.get("Cache-Control") == expected_cache
    assert await resp.read() == FAKE_JPEG
    getattr(mock_client, expected_method).assert_awaited_once_with(*expected_args)


async def test_image_proxy_missing_or_expired_signature_returns_403_not_401(
    hass: HomeAssistant,
    hass_client_no_auth: ClientSessionGenerator,
) -> None:
    """Missing/expired authSig without Authorization header returns 403 (prevents IP ban)."""
    entry, _ = _attach_mock_entry(hass)
    await _register_views(hass)

    http_client = await hass_client_no_auth()

    # Plain unsigned request -> 403 Forbidden (not 401)
    resp = await http_client.get(f"/api/ha_vision/image/{entry.entry_id}/face/f1")
    assert resp.status == 403

    # Expired/invalid authSig without Authorization header -> 403 Forbidden (not 401)
    resp_expired = await http_client.get(
        f"/api/ha_vision/image/{entry.entry_id}/face/f1?authSig=expired.invalid.token"
    )
    assert resp_expired.status == 403

    # Invalid Authorization: Bearer header -> 401 Unauthorized (real auth attempt)
    resp_bearer = await http_client.get(
        f"/api/ha_vision/image/{entry.entry_id}/face/f1",
        headers={"Authorization": "Bearer invalid-token"},
    )
    assert resp_bearer.status == 401


async def test_image_proxy_non_admin_bearer_restricted_on_admin_kinds(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Non-admin Bearer users are forbidden from face/sample/snapshot but allowed camera_*."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)

    ro_client = await hass_client(access_token=hass_read_only_access_token)

    for admin_kind in ("face", "sample", "snapshot"):
        resp = await ro_client.get(f"/api/ha_vision/image/{entry.entry_id}/{admin_kind}/item-1")
        assert resp.status == 403
    mock_client.get_image.assert_not_called()

    for cam_kind in ("camera_person", "camera_face", "camera_snapshot"):
        resp = await ro_client.get(
            f"/api/ha_vision/image/{entry.entry_id}/{cam_kind}/laboratorio"
        )
        assert resp.status == 200


def test_extract_image_id_helper() -> None:
    """Shared extract_image_id handles engine URLs, query strings, and empty fallback."""
    assert extract_image_id("/api/images/sample/samp-42.jpg", "fallback") == "samp-42"
    assert extract_image_id("/api/images/face/f-9.jpg?v=1", "fallback") == "f-9"
    assert extract_image_id("", "fallback-id") == "fallback-id"


async def test_image_proxy_error_cases(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
) -> None:
    """Test invalid kind (400), missing image (404), missing entry (404), and engine down (502)."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)
    http_client = await hass_client()

    # Invalid kind -> 400
    resp = await http_client.get(f"/api/ha_vision/image/{entry.entry_id}/invalid/x")
    assert resp.status == 400

    # Unknown config entry -> 404
    resp = await http_client.get("/api/ha_vision/image/nonexistent/face/f1")
    assert resp.status == 404

    # Missing image -> 404
    mock_client.get_image.return_value = None
    resp = await http_client.get(f"/api/ha_vision/image/{entry.entry_id}/face/missing")
    assert resp.status == 404

    # Engine connection error -> 502
    mock_client.get_image.side_effect = EngineConnectionError("down")
    resp = await http_client.get(f"/api/ha_vision/image/{entry.entry_id}/face/f1")
    assert resp.status == 502


async def test_sample_upload_success(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
) -> None:
    """Admin multipart upload forwards to EngineClient and returns sample with signed image_url."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)
    http_client = await hass_client()

    form = aiohttp.FormData()
    form.add_field("file", FAKE_JPEG, filename="maxuel.jpg", content_type="image/jpeg")

    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=form,
    )
    assert resp.status == 200
    body = await resp.json()
    assert body["id"] == "samp-1"
    assert body["person_id"] == "p-1"
    assert f"/api/ha_vision/image/{entry.entry_id}/sample/samp-1" in body["image_url"]
    assert "authSig=" in body["image_url"]
    mock_client.upload_sample.assert_awaited_once_with(
        "p-1", FAKE_JPEG, "maxuel.jpg", "image/jpeg"
    )


@pytest.mark.parametrize(
    "reason",
    [
        "no_face",
        "multiple_faces",
        "blurry",
        "too_small",
        "not_frontal",
        "low_confidence",
        "invalid_image",
    ],
)
async def test_sample_upload_422_quality_reasons(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    reason: str,
) -> None:
    """Engine 422 quality-gate rejections are forwarded with error + reason JSON."""
    entry, mock_client = _attach_mock_entry(hass)
    mock_client.upload_sample.side_effect = EngineError(
        f"Rejected: {reason}",
        status=422,
        reason=reason,
    )
    await _register_views(hass)
    http_client = await hass_client()

    form = aiohttp.FormData()
    form.add_field("file", FAKE_JPEG, filename="bad.jpg", content_type="image/jpeg")

    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=form,
    )
    assert resp.status == 422
    body = await resp.json()
    assert body == {"error": f"Rejected: {reason}", "reason": reason}


async def test_sample_upload_rejects_non_admin(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    hass_read_only_access_token: str,
) -> None:
    """Non-admin users receive 403 Forbidden on sample upload."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)

    http_client = await hass_client(access_token=hass_read_only_access_token)

    form = aiohttp.FormData()
    form.add_field("file", FAKE_JPEG, filename="photo.jpg", content_type="image/jpeg")

    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=form,
    )
    assert resp.status == 403
    mock_client.upload_sample.assert_not_called()


async def test_sample_upload_validation_errors(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Test non-multipart (400), empty file (400), oversized file (413), and engine down (502)."""
    entry, mock_client = _attach_mock_entry(hass)
    await _register_views(hass)
    http_client = await hass_client()

    # Non-multipart -> 400
    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=b"raw-bytes",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert resp.status == 400

    # Empty file -> 400
    form = aiohttp.FormData()
    form.add_field("file", b"", filename="empty.jpg", content_type="image/jpeg")
    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=form,
    )
    assert resp.status == 400

    # Oversized file -> 413 (use monkeypatch to avoid allocating >10 MB in test)
    monkeypatch.setattr("custom_components.ha_vision.http.MAX_UPLOAD_BYTES", 16)
    assert MAX_UPLOAD_BYTES == 10 * 1024 * 1024
    big_form = aiohttp.FormData()
    big_form.add_field("file", b"x" * 64, filename="big.jpg", content_type="image/jpeg")
    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=big_form,
    )
    assert resp.status == 413
    assert (await resp.json())["reason"] == "file_too_large"

    # Missing entry -> 404
    resp = await http_client.post("/api/ha_vision/upload/missing/p-1", data=b"x")
    assert resp.status == 404

    # Engine connection error -> 502
    monkeypatch.setattr("custom_components.ha_vision.http.MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
    mock_client.upload_sample.side_effect = EngineConnectionError("timeout")
    ok_form = aiohttp.FormData()
    ok_form.add_field("file", FAKE_JPEG, filename="ok.jpg", content_type="image/jpeg")
    resp = await http_client.post(
        f"/api/ha_vision/upload/{entry.entry_id}/p-1",
        data=ok_form,
    )
    assert resp.status == 502
