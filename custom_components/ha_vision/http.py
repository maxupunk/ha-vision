"""Authenticated HTTP views (image proxy and sample upload) for HA Vision."""

from __future__ import annotations

from datetime import timedelta
from http import HTTPStatus
from pathlib import PurePosixPath
from typing import Any, Literal, cast
from urllib.parse import quote

from aiohttp import hdrs, web
from homeassistant.components.http import (
    KEY_AUTHENTICATED,
    KEY_HASS_USER,
    HomeAssistantView,
)
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant

from .api import EngineConnectionError, EngineError
from .const import DOMAIN
from .hub import HaVisionConfigEntry

IMAGE_PROXY_URL = "/api/ha_vision/image/{entry_id}/{kind}/{item_id}"
SAMPLE_UPLOAD_URL = "/api/ha_vision/upload/{entry_id}/{person_id}"

VALID_IMAGE_KINDS: frozenset[str] = frozenset(
    {"face", "sample", "snapshot", "camera_person", "camera_face", "camera_snapshot"}
)
_ADMIN_ONLY_IMAGE_KINDS: frozenset[str] = frozenset({"face", "sample", "snapshot"})
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_SIGNED_URL_TTL = timedelta(minutes=15)


def extract_image_id(url: str, fallback_id: str) -> str:
    """Extract an image ID from an engine image URL, falling back to item ID."""
    if not url:
        return fallback_id
    stem = PurePosixPath(url.split("?", 1)[0]).stem
    return stem or fallback_id


def sign_image_url(hass: HomeAssistant, entry_id: str, kind: str, item_id: str) -> str:
    """Return a Home Assistant signed URL for an HA Vision image proxy endpoint."""
    safe_entry = quote(entry_id, safe="")
    safe_kind = quote(kind, safe="")
    safe_item = quote(item_id, safe="")
    path = f"/api/ha_vision/image/{safe_entry}/{safe_kind}/{safe_item}"
    return async_sign_path(hass, path, _SIGNED_URL_TTL)


def _get_loaded_entry(hass: HomeAssistant, entry_id: str) -> HaVisionConfigEntry | None:
    """Return the loaded HA Vision config entry matching entry_id, or None."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN:
        return None
    if getattr(entry, "runtime_data", None) is None:
        return None
    return cast(HaVisionConfigEntry, entry)


class HaVisionImageView(HomeAssistantView):
    """Proxy JPEG images from the engine through Home Assistant auth/signed URLs."""

    url = IMAGE_PROXY_URL
    name = "api:ha_vision:image"
    requires_auth = False

    async def get(
        self,
        request: web.Request,
        entry_id: str,
        kind: str,
        item_id: str,
    ) -> web.Response:
        """Fetch and stream a JPEG image from the HA Vision engine."""
        if not request.get(KEY_AUTHENTICATED, False):
            if hdrs.AUTHORIZATION in request.headers:
                # Failed Bearer auth attempt — return 401 so ban middleware tracks it.
                raise web.HTTPUnauthorized
            # Missing or expired authSig on an <img> request — return 403 so HA's
            # IP-ban middleware never counts benign expired signed URLs as bad logins.
            raise web.HTTPForbidden

        if kind not in VALID_IMAGE_KINDS:
            return web.Response(
                status=HTTPStatus.BAD_REQUEST,
                text=f"Invalid image kind: {kind}",
            )

        if kind in _ADMIN_ONLY_IMAGE_KINDS:
            user = request.get(KEY_HASS_USER)
            if (
                user is not None
                and not getattr(user, "is_admin", False)
                and not getattr(user, "system_generated", False)
            ):
                raise web.HTTPForbidden

        hass: HomeAssistant = request.app["hass"]
        entry = _get_loaded_entry(hass, entry_id)
        if entry is None:
            return web.Response(
                status=HTTPStatus.NOT_FOUND,
                text="HA Vision entry not found",
            )

        client = entry.runtime_data.client
        try:
            if kind == "camera_person":
                data = await client.get_camera_image(item_id, "person")
            elif kind == "camera_face":
                data = await client.get_camera_image(item_id, "face")
            elif kind == "camera_snapshot":
                data = await client.get_camera_image(item_id, "snapshot")
            else:
                stored_kind = cast(Literal["face", "sample", "snapshot"], kind)
                data = await client.get_image(stored_kind, item_id)
        except EngineError as err:
            return web.Response(status=err.status, text=err.message)
        except EngineConnectionError:
            return web.Response(
                status=HTTPStatus.BAD_GATEWAY,
                text="HA Vision engine unavailable",
            )

        if not data:
            return web.Response(
                status=HTTPStatus.NOT_FOUND,
                text="Image not found",
            )

        cache_control = "no-store" if kind == "camera_snapshot" else "private, max-age=60"
        return web.Response(
            body=data,
            content_type="image/jpeg",
            headers={"Cache-Control": cache_control},
        )


class HaVisionSampleUploadView(HomeAssistantView):
    """Admin-only multipart upload endpoint forwarding face samples to the engine."""

    url = SAMPLE_UPLOAD_URL
    name = "api:ha_vision:upload"
    requires_auth = True

    async def post(
        self,
        request: web.Request,
        entry_id: str,
        person_id: str,
    ) -> web.Response:
        """Accept a multipart image file, validate size, and upload to the engine."""
        user = request.get("hass_user")
        if user is None or not getattr(user, "is_admin", False):
            return self.json(
                {"error": "Admin access required", "reason": "unauthorized"},
                status_code=HTTPStatus.FORBIDDEN,
            )

        hass: HomeAssistant = request.app["hass"]
        entry = _get_loaded_entry(hass, entry_id)
        if entry is None:
            return self.json(
                {"error": "HA Vision entry not found", "reason": "not_found"},
                status_code=HTTPStatus.NOT_FOUND,
            )

        if not (request.content_type or "").startswith("multipart/"):
            return self.json(
                {"error": "Expected multipart/form-data upload", "reason": "invalid_request"},
                status_code=HTTPStatus.BAD_REQUEST,
            )

        try:
            reader = await request.multipart()
        except (AssertionError, ValueError):
            return self.json(
                {"error": "Invalid multipart payload", "reason": "invalid_request"},
                status_code=HTTPStatus.BAD_REQUEST,
            )

        file_bytes = bytearray()
        filename = "sample.jpg"
        content_type = "image/jpeg"
        found_file = False

        while (part := await reader.next()) is not None:
            if part.name != "file":
                await part.release()
                continue
            found_file = True
            filename = part.filename or filename
            content_type = part.headers.get("Content-Type") or content_type
            while True:
                chunk = await part.read_chunk(64 * 1024)
                if not chunk:
                    break
                file_bytes.extend(chunk)
                if len(file_bytes) > MAX_UPLOAD_BYTES:
                    return self.json(
                        {
                            "error": "Uploaded file exceeds 10 MB limit",
                            "reason": "file_too_large",
                        },
                        status_code=HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    )
            break

        if not found_file or not file_bytes:
            return self.json(
                {"error": "Uploaded file is empty or missing", "reason": "empty_file"},
                status_code=HTTPStatus.BAD_REQUEST,
            )

        client = entry.runtime_data.client
        try:
            sample = await client.upload_sample(
                person_id,
                bytes(file_bytes),
                filename,
                content_type,
            )
        except EngineError as err:
            return self.json(
                {"error": err.message, "reason": err.reason},
                status_code=err.status,
            )
        except EngineConnectionError as err:
            return self.json(
                {"error": str(err), "reason": "engine_unavailable"},
                status_code=HTTPStatus.BAD_GATEWAY,
            )

        payload: dict[str, Any] = sample.to_dict()
        sample_img_id = extract_image_id(sample.image_url, sample.id)
        payload["image_url"] = sign_image_url(hass, entry_id, "sample", sample_img_id)
        return self.json(payload, status_code=HTTPStatus.OK)
