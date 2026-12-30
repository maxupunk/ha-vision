"""Async HTTP & WebSocket API client for the HA Vision engine."""

from __future__ import annotations

from collections.abc import AsyncIterator
import json
from typing import Any, Final, Literal
from urllib.parse import quote

import aiohttp

from .const import DEFAULT_PORT
from .models import (
    EngineConfig,
    FaceSample,
    IdentifyResult,
    Person,
    ReviewFacesPage,
)

_UNSET: Final = object()


class EngineConnectionError(Exception):
    """Raised when the HA Vision engine is unreachable or returns a 5xx error."""


class EngineError(Exception):
    """Raised when the HA Vision engine returns a 4xx client/validation error."""

    def __init__(
        self,
        message: str,
        status: int,
        reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status = status
        self.reason = reason


def _format_host(host: str) -> str:
    """Format host for URL usage, bracketing bare IPv6 addresses."""
    stripped = host.strip()
    if ":" in stripped and not stripped.startswith("["):
        return f"[{stripped}]"
    return stripped


class EngineClient:
    """Async client for communicating with the HA Vision engine service."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        port: int = DEFAULT_PORT,
        api_key: str | None = None,
        *,
        timeout: float = 15.0,
        identify_timeout: float = 30.0,
    ) -> None:
        self._session = session
        self._host = host.strip()
        self._port = int(port)
        self._api_key = (api_key or "").strip() or None
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        self._identify_timeout = aiohttp.ClientTimeout(total=identify_timeout)

    @property
    def host(self) -> str:
        """Return configured engine host."""
        return self._host

    @property
    def port(self) -> int:
        """Return configured engine port."""
        return self._port

    @property
    def base_url(self) -> str:
        """Return base HTTP URL of the engine."""
        return f"http://{_format_host(self._host)}:{self._port}"

    @property
    def ws_url(self) -> str:
        """Return WebSocket URL of the engine (without query parameters)."""
        return f"ws://{_format_host(self._host)}:{self._port}/api/ws"

    def _headers(self) -> dict[str, str]:
        """Build request headers including optional API key."""
        if self._api_key:
            return {"X-Api-Key": self._api_key}
        return {}

    async def _raise_for_status(self, resp: aiohttp.ClientResponse) -> None:
        """Raise typed errors for non-2xx responses."""
        if resp.status < 400:
            return

        detail = resp.reason or f"HTTP {resp.status}"
        reason: str | None = None
        try:
            body = await resp.json(content_type=None)
            if isinstance(body, dict):
                detail = str(
                    body.get("detail")
                    or body.get("message")
                    or body.get("error")
                    or detail
                )
                raw_reason = body.get("reason")
                if raw_reason is not None:
                    reason = str(raw_reason)
        except (ValueError, aiohttp.ContentTypeError):
            text = (await resp.text()).strip()
            if text:
                detail = text[:300]

        if resp.status >= 500:
            raise EngineConnectionError(f"Engine server error ({resp.status}): {detail}")
        raise EngineError(detail, status=resp.status, reason=reason)

    async def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        data: aiohttp.FormData | None = None,
        request_timeout: aiohttp.ClientTimeout | None = None,
    ) -> Any:
        """Perform an HTTP request and parse JSON response."""
        url = f"{self.base_url}{path}"
        try:
            async with self._session.request(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                params=params,
                data=data,
                timeout=request_timeout or self._timeout,
            ) as resp:
                await self._raise_for_status(resp)
                if resp.status == 204:
                    return None
                raw = await resp.read()
                if not raw:
                    return None
                return json.loads(raw)
        except (EngineError, EngineConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError, json.JSONDecodeError) as err:
            raise EngineConnectionError(f"Failed to communicate with engine: {err}") from err

    async def _request_bytes(self, path: str) -> bytes | None:
        """Fetch raw binary data; returns None on HTTP 404."""
        url = f"{self.base_url}{path}"
        try:
            async with self._session.get(
                url,
                headers=self._headers(),
                timeout=self._timeout,
            ) as resp:
                if resp.status == 404:
                    return None
                await self._raise_for_status(resp)
                return await resp.read()
        except (EngineError, EngineConnectionError):
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EngineConnectionError(f"Failed to fetch image from engine: {err}") from err

    # ------------------------------------------------------------------
    # Health & Configuration
    # ------------------------------------------------------------------

    async def health(self) -> dict[str, Any]:
        """Return engine health status."""
        result = await self._request_json("GET", "/api/health")
        if not isinstance(result, dict):
            raise EngineConnectionError("Invalid health payload from engine")
        return result

    async def get_config(self) -> EngineConfig:
        """Fetch full engine configuration."""
        data = await self._request_json("GET", "/api/config")
        return EngineConfig.from_dict(data or {})

    async def put_config(self, payload: EngineConfig | dict[str, Any]) -> EngineConfig:
        """Push full settings + camera configuration to the engine."""
        body = payload.to_dict() if isinstance(payload, EngineConfig) else payload
        data = await self._request_json("PUT", "/api/config", json_body=body)
        return EngineConfig.from_dict(data or {})

    # ------------------------------------------------------------------
    # Cameras
    # ------------------------------------------------------------------

    async def set_camera_enabled(self, camera_id: str, enabled: bool) -> dict[str, Any]:
        """Enable or disable processing on a camera."""
        safe_id = quote(camera_id, safe="")
        data = await self._request_json(
            "PATCH",
            f"/api/cameras/{safe_id}",
            json_body={"enabled": bool(enabled)},
        )
        return data if isinstance(data, dict) else {"id": camera_id, "enabled": bool(enabled)}

    async def identify(self, camera_id: str, duration_s: float = 3.0) -> list[IdentifyResult]:
        """Run on-demand best-shot identification on a camera."""
        safe_id = quote(camera_id, safe="")
        data = await self._request_json(
            "POST",
            f"/api/cameras/{safe_id}/identify",
            json_body={"duration_s": float(duration_s)},
            request_timeout=self._identify_timeout,
        )
        raw_results = data.get("results", []) if isinstance(data, dict) else []
        return [IdentifyResult.from_dict(item) for item in raw_results]

    async def capture_sample(
        self,
        camera_id: str,
        person_id: str,
        duration_s: float = 3.0,
    ) -> FaceSample:
        """Capture a training sample directly from a live camera."""
        safe_id = quote(camera_id, safe="")
        data = await self._request_json(
            "POST",
            f"/api/cameras/{safe_id}/capture_sample",
            json_body={"person_id": person_id, "duration_s": float(duration_s)},
            request_timeout=self._identify_timeout,
        )
        return FaceSample.from_dict(data)

    async def label_gaze(self, camera_id: str, ts: float, intended: bool) -> None:
        """Tell the engine whether a reported gaze was really meant for the camera."""
        await self._request_json(
            "POST",
            f"/api/cameras/{quote(camera_id, safe='')}/gaze_label",
            json_body={"ts": ts, "intended": intended},
        )

    async def get_camera_image(
        self,
        camera_id: str,
        kind: Literal["person", "face", "snapshot"],
    ) -> bytes | None:
        """Fetch latest person snapshot, face crop, or live snapshot JPEG for a camera."""
        if kind not in ("person", "face", "snapshot"):
            raise ValueError(f"Unsupported camera image kind: {kind}")
        safe_id = quote(camera_id, safe="")
        return await self._request_bytes(f"/api/cameras/{safe_id}/latest/{kind}.jpg")

    # ------------------------------------------------------------------
    # Persons & Samples
    # ------------------------------------------------------------------

    async def list_persons(self) -> list[Person]:
        """Return all registered persons."""
        data = await self._request_json("GET", "/api/persons")
        if not isinstance(data, list):
            return []
        return [Person.from_dict(item) for item in data]

    async def create_person(
        self,
        name: str,
        person_entity_id: str | None = None,
    ) -> Person:
        """Create a new person."""
        payload: dict[str, Any] = {"name": name}
        if person_entity_id is not None:
            payload["person_entity_id"] = person_entity_id
        data = await self._request_json("POST", "/api/persons", json_body=payload)
        return Person.from_dict(data)

    async def update_person(
        self,
        person_id: str,
        *,
        name: str | object = _UNSET,
        person_entity_id: str | None | object = _UNSET,
    ) -> Person:
        """Update a person's name and/or linked Home Assistant person entity."""
        payload: dict[str, Any] = {}
        if name is not _UNSET:
            payload["name"] = name
        if person_entity_id is not _UNSET:
            payload["person_entity_id"] = person_entity_id
        safe_id = quote(person_id, safe="")
        data = await self._request_json("PATCH", f"/api/persons/{safe_id}", json_body=payload)
        return Person.from_dict(data)

    async def delete_person(self, person_id: str) -> None:
        """Delete a person and all their training samples."""
        safe_id = quote(person_id, safe="")
        await self._request_json("DELETE", f"/api/persons/{safe_id}")

    async def list_samples(self, person_id: str) -> list[FaceSample]:
        """List stored training samples for a person."""
        safe_id = quote(person_id, safe="")
        data = await self._request_json("GET", f"/api/persons/{safe_id}/samples")
        if not isinstance(data, list):
            return []
        return [FaceSample.from_dict(item) for item in data]

    async def upload_sample(
        self,
        person_id: str,
        data: bytes,
        filename: str,
        content_type: str = "image/jpeg",
    ) -> FaceSample:
        """Upload a photo to train a person (validated by static quality gates)."""
        form = aiohttp.FormData()
        form.add_field(
            "file",
            data,
            filename=filename or "sample.jpg",
            content_type=content_type or "image/jpeg",
        )
        safe_id = quote(person_id, safe="")
        resp = await self._request_json("POST", f"/api/persons/{safe_id}/samples", data=form)
        return FaceSample.from_dict(resp)

    async def delete_sample(self, sample_id: str) -> None:
        """Delete a single training sample."""
        safe_id = quote(sample_id, safe="")
        await self._request_json("DELETE", f"/api/samples/{safe_id}")

    # ------------------------------------------------------------------
    # Review Queue (Faces) & Stored Images
    # ------------------------------------------------------------------

    async def list_faces(
        self,
        status: str = "pending",
        limit: int = 50,
        offset: int = 0,
    ) -> ReviewFacesPage:
        """List faces in the review queue."""
        data = await self._request_json(
            "GET",
            "/api/faces",
            params={"status": status, "limit": int(limit), "offset": int(offset)},
        )
        return ReviewFacesPage.from_dict(data or {})

    async def assign_face(
        self,
        face_id: str,
        *,
        person_id: str | None = None,
        new_person_name: str | None = None,
    ) -> dict[str, Any]:
        """Assign a review face to an existing or newly created person."""
        payload: dict[str, Any] = {}
        if person_id is not None:
            payload["person_id"] = person_id
        if new_person_name is not None:
            payload["new_person_name"] = new_person_name
        safe_id = quote(face_id, safe="")
        data = await self._request_json("POST", f"/api/faces/{safe_id}/assign", json_body=payload)
        return data if isinstance(data, dict) else {"status": "assigned"}

    async def discard_face(self, face_id: str) -> dict[str, Any]:
        """Mark a review face as discarded."""
        safe_id = quote(face_id, safe="")
        data = await self._request_json("POST", f"/api/faces/{safe_id}/discard")
        return data if isinstance(data, dict) else {"status": "discarded"}

    async def delete_face(self, face_id: str) -> None:
        """Permanently delete a review face and its stored image files."""
        safe_id = quote(face_id, safe="")
        await self._request_json("DELETE", f"/api/faces/{safe_id}")

    async def get_image(
        self,
        kind: Literal["face", "sample", "snapshot"],
        image_id: str,
    ) -> bytes | None:
        """Fetch a stored face crop, sample crop, or snapshot JPEG."""
        if kind not in ("face", "sample", "snapshot"):
            raise ValueError(f"Unsupported image kind: {kind}")
        safe_id = quote(image_id, safe="")
        return await self._request_bytes(f"/api/images/{kind}/{safe_id}.jpg")

    # ------------------------------------------------------------------
    # WebSocket Stream
    # ------------------------------------------------------------------

    async def ws_messages(self) -> AsyncIterator[dict[str, Any]]:
        """Yield JSON messages pushed by the engine WebSocket stream."""
        try:
            async with self._session.ws_connect(
                self.ws_url,
                headers=self._headers(),
                heartbeat=30.0,
            ) as ws:
                async for msg in ws:
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        try:
                            parsed = json.loads(msg.data)
                        except json.JSONDecodeError as err:
                            raise EngineConnectionError(
                                f"Invalid JSON over engine WebSocket: {err}"
                            ) from err
                        if isinstance(parsed, dict):
                            yield parsed
                    elif msg.type in (
                        aiohttp.WSMsgType.CLOSE,
                        aiohttp.WSMsgType.CLOSING,
                        aiohttp.WSMsgType.CLOSED,
                    ):
                        break
                    elif msg.type == aiohttp.WSMsgType.ERROR:
                        raise EngineConnectionError(f"Engine WebSocket error: {ws.exception()}")
        except (EngineConnectionError, EngineError):
            raise
        except (aiohttp.ClientError, TimeoutError) as err:
            raise EngineConnectionError(f"Engine WebSocket connection failed: {err}") from err
