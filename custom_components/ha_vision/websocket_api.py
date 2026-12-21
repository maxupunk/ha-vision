"""WebSocket API commands for the native HA Vision sidebar panel."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import MappingProxyType
from typing import Any, cast

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry, ConfigEntryState, ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
import voluptuous as vol

from .api import EngineConnectionError, EngineError
from .config_flow import build_camera_subentry_data
from .const import (
    CAMERA_STATUS_ONLINE,
    CONF_CAMERA_ENTITY_ID,
    CONF_DETECT_URL,
    CONF_FACE_FPS,
    CONF_FPS,
    CONF_HEARTBEAT_S,
    CONF_MIN_FRAMES_ON,
    CONF_MOTION_THRESHOLD,
    CONF_OFF_DELAY_S,
    CONF_PERSON_CONFIDENCE,
    CONF_RECORD_URL,
    CONF_SOURCE_TYPE,
    DEFAULT_FACE_FPS,
    DEFAULT_FPS,
    DEFAULT_HEARTBEAT_S,
    DEFAULT_MIN_FRAMES_ON,
    DEFAULT_MOTION_THRESHOLD,
    DEFAULT_OFF_DELAY_S,
    DEFAULT_PERSON_CONFIDENCE,
    DOMAIN,
    SOURCE_TYPE_HA_CAMERA,
    SOURCE_TYPE_RTSP,
    SUBENTRY_TYPE_CAMERA,
    signal_camera_state,
    signal_connection_changed,
    signal_faces_changed,
    signal_persons_changed,
)
from .http import extract_image_id, sign_image_url
from .hub import (
    HaVisionConfigEntry,
    HaVisionHub,
    cancel_reload_suppression,
    suppress_next_reload,
)
from .models import CameraState, VisionSettings


def async_register_commands(hass: HomeAssistant) -> None:
    """Register all HA Vision WebSocket API commands."""
    for command in (
        ws_info,
        ws_persons_list,
        ws_persons_create,
        ws_persons_update,
        ws_persons_delete,
        ws_samples_list,
        ws_samples_delete,
        ws_faces_list,
        ws_faces_assign,
        ws_faces_discard,
        ws_faces_bulk_discard,
        ws_faces_delete,
        ws_cameras_add,
        ws_cameras_set_enabled,
        ws_cameras_identify,
        ws_cameras_capture_sample,
        ws_subscribe,
    ):
        websocket_api.async_register_command(hass, command)


def _resolve_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> HaVisionConfigEntry | None:
    """Resolve the target HA Vision config entry or send a WS error."""
    entry_id: str | None = msg.get("entry_id")
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN or getattr(entry, "runtime_data", None) is None:
            connection.send_error(
                msg["id"],
                "not_found",
                f"HA Vision entry '{entry_id}' is not loaded",
            )
            return None
        return cast(HaVisionConfigEntry, entry)

    entries = hass.config_entries.async_entries(DOMAIN)
    loaded = [
        e
        for e in entries
        if e.state is ConfigEntryState.LOADED and getattr(e, "runtime_data", None) is not None
    ]
    if loaded:
        return cast(HaVisionConfigEntry, loaded[0])

    with_runtime = [e for e in entries if getattr(e, "runtime_data", None) is not None]
    if with_runtime:
        return cast(HaVisionConfigEntry, with_runtime[0])

    connection.send_error(
        msg["id"],
        "not_found",
        "No loaded HA Vision config entry found",
    )
    return None


def _resolve_config_entry(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> ConfigEntry | None:
    """Resolve an HA Vision config entry for subentry mutations (safe during reloads)."""
    entry_id: str | None = msg.get("entry_id")
    if entry_id:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            connection.send_error(
                msg["id"],
                "not_found",
                f"HA Vision entry '{entry_id}' was not found",
            )
            return None
        return entry

    entries = hass.config_entries.async_entries(DOMAIN)
    loaded = [e for e in entries if e.state is ConfigEntryState.LOADED]
    if loaded:
        return loaded[0]
    if entries:
        return entries[0]

    connection.send_error(
        msg["id"],
        "not_found",
        "No HA Vision config entry found",
    )
    return None


def _send_engine_error(
    connection: websocket_api.ActiveConnection,
    msg_id: int,
    err: EngineError | EngineConnectionError,
) -> None:
    """Map an engine exception to a structured Home Assistant WS error."""
    if isinstance(err, EngineError):
        code = err.reason or f"http_{err.status}"
        connection.send_error(msg_id, code, err.message)
        return
    connection.send_error(msg_id, "engine_unavailable", str(err))


def _serialize_camera(
    hass: HomeAssistant,
    entry_id: str,
    camera_id: str,
    camera_name: str,
    state: CameraState,
) -> dict[str, Any]:
    """Serialize a camera state with signed image URLs only when captures/streams exist."""
    last_face_ts = (
        state.last_face_ts
        if state.last_face_ts is not None
        else (state.last_face.ts if state.last_face is not None else None)
    )
    has_person_image = state.last_person_ts is not None
    has_face_image = state.last_face is not None or state.last_face_ts is not None
    is_online = state.status == CAMERA_STATUS_ONLINE

    return {
        "id": camera_id,
        "name": camera_name,
        "enabled": state.enabled,
        "occupancy": state.occupancy,
        "person_count": state.person_count,
        "status": state.status,
        "error": state.error,
        "last_face": state.last_face.to_dict() if state.last_face else None,
        "last_person_ts": state.last_person_ts,
        "last_face_ts": last_face_ts,
        "last_state_ts": state.last_state_ts,
        "last_person_url": (
            sign_image_url(hass, entry_id, "camera_person", camera_id)
            if has_person_image
            else None
        ),
        "last_face_url": (
            sign_image_url(hass, entry_id, "camera_face", camera_id)
            if has_face_image
            else None
        ),
        "snapshot_url": (
            sign_image_url(hass, entry_id, "camera_snapshot", camera_id)
            if is_online
            else None
        ),
    }


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/info",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_info(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return high-level status, cameras, persons, HA persons, health, and settings."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    hub = entry.runtime_data.hub
    client = entry.runtime_data.client

    health_res, config_res, persons_res = await asyncio.gather(
        client.health(),
        client.get_config(),
        hub.async_refresh_persons(),
        return_exceptions=True,
    )

    if isinstance(health_res, BaseException):
        if not isinstance(health_res, (EngineConnectionError, EngineError)):
            raise health_res
        health: dict[str, Any] | None = None
    else:
        health = health_res

    if isinstance(config_res, BaseException):
        if not isinstance(config_res, (EngineConnectionError, EngineError)):
            raise config_res
        settings: dict[str, Any] = VisionSettings.from_dict(dict(entry.options)).to_dict()
    else:
        settings = config_res.settings.to_dict()

    if isinstance(persons_res, BaseException):
        if not isinstance(persons_res, (EngineConnectionError, EngineError)):
            raise persons_res
        persons = list(hub.persons.values())
    else:
        persons = persons_res

    camera_ids: list[str] = list(dict.fromkeys([*hub.get_camera_subentries(), *hub.cameras]))
    cameras = [
        _serialize_camera(
            hass,
            entry.entry_id,
            cam_id,
            hub.get_camera_name(cam_id),
            hub.get_camera_state(cam_id),
        )
        for cam_id in camera_ids
    ]

    ha_persons = sorted(
        (
            {
                "entity_id": state.entity_id,
                "name": state.name or state.entity_id,
            }
            for state in hass.states.async_all("person")
        ),
        key=lambda item: item["name"].casefold(),
    )

    connection.send_result(
        msg["id"],
        {
            "entry_id": entry.entry_id,
            "connected": hub.connected,
            "health": health,
            "settings": settings,
            "cameras": cameras,
            "persons": [person.to_dict() for person in persons],
            "ha_persons": ha_persons,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/persons/list",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_persons_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List all registered persons from the engine."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        persons = await entry.runtime_data.hub.async_refresh_persons()
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(
        msg["id"],
        {"persons": [person.to_dict() for person in persons]},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/persons/create",
        vol.Optional("entry_id"): str,
        vol.Required("name"): str,
        vol.Optional("person_entity_id"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_persons_create(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Create a new person in the engine."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        person = await entry.runtime_data.client.create_person(
            msg["name"],
            person_entity_id=msg.get("person_entity_id"),
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], person.to_dict())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/persons/update",
        vol.Optional("entry_id"): str,
        vol.Required("person_id"): str,
        vol.Optional("name"): str,
        vol.Optional("person_entity_id"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_persons_update(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Update a person's name and/or linked Home Assistant person entity."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    kwargs: dict[str, Any] = {}
    if "name" in msg:
        kwargs["name"] = msg["name"]
    if "person_entity_id" in msg:
        kwargs["person_entity_id"] = msg["person_entity_id"]

    try:
        person = await entry.runtime_data.client.update_person(msg["person_id"], **kwargs)
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], person.to_dict())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/persons/delete",
        vol.Optional("entry_id"): str,
        vol.Required("person_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_persons_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a person and all of their face samples."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        await entry.runtime_data.client.delete_person(msg["person_id"])
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], {"deleted": True, "person_id": msg["person_id"]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/samples/list",
        vol.Optional("entry_id"): str,
        vol.Required("person_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_samples_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List training samples for a person with signed image URLs."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        samples = await entry.runtime_data.client.list_samples(msg["person_id"])
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    serialized: list[dict[str, Any]] = []
    for sample in samples:
        item = sample.to_dict()
        sample_img_id = extract_image_id(sample.image_url, sample.id)
        item["image_url"] = sign_image_url(hass, entry.entry_id, "sample", sample_img_id)
        serialized.append(item)

    connection.send_result(msg["id"], {"samples": serialized})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/samples/delete",
        vol.Optional("entry_id"): str,
        vol.Required("sample_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_samples_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Delete a single face training sample."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        await entry.runtime_data.client.delete_sample(msg["sample_id"])
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], {"deleted": True, "sample_id": msg["sample_id"]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/faces/list",
        vol.Optional("entry_id"): str,
        vol.Optional("status", default="pending"): str,
        vol.Optional("limit", default=50): vol.All(vol.Coerce(int), vol.Range(min=1, max=200)),
        vol.Optional("offset", default=0): vol.All(vol.Coerce(int), vol.Range(min=0)),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_faces_list(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """List faces from the review queue with signed face and snapshot URLs."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        page = await entry.runtime_data.client.list_faces(
            status=msg["status"],
            limit=msg["limit"],
            offset=msg["offset"],
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    items: list[dict[str, Any]] = []
    for face in page.items:
        item = face.to_dict()
        face_img_id = extract_image_id(face.image_url, face.id)
        item["image_url"] = sign_image_url(hass, entry.entry_id, "face", face_img_id)
        if face.snapshot_url:
            snap_img_id = extract_image_id(face.snapshot_url, face.id)
            item["snapshot_url"] = sign_image_url(hass, entry.entry_id, "snapshot", snap_img_id)
        else:
            item["snapshot_url"] = ""
        items.append(item)

    connection.send_result(msg["id"], {"items": items, "total": page.total})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/faces/assign",
        vol.Optional("entry_id"): str,
        vol.Required("face_id"): str,
        vol.Optional("person_id"): vol.Any(str, None),
        vol.Optional("new_person_name"): vol.Any(str, None),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_faces_assign(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Assign a review face to an existing person or create a new person."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    person_id: str | None = msg.get("person_id") or None
    new_person_name: str | None = msg.get("new_person_name") or None
    if not person_id and not new_person_name:
        connection.send_error(
            msg["id"],
            "invalid_format",
            "Either person_id or new_person_name must be provided",
        )
        return

    try:
        result = await entry.runtime_data.client.assign_face(
            msg["face_id"],
            person_id=person_id,
            new_person_name=new_person_name,
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], result)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/faces/discard",
        vol.Optional("entry_id"): str,
        vol.Required("face_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_faces_discard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Mark a review face as discarded."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        await entry.runtime_data.client.discard_face(msg["face_id"])
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], {"discarded": True, "face_id": msg["face_id"]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/faces/bulk_discard",
        vol.Optional("entry_id"): str,
        vol.Required("face_ids"): [str],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_faces_bulk_discard(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Discard multiple review faces in one call."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    client = entry.runtime_data.client
    sem = asyncio.Semaphore(5)

    async def _discard_one(face_id: str) -> tuple[str, str | None]:
        async with sem:
            try:
                await client.discard_face(face_id)
            except (EngineConnectionError, EngineError) as err:
                return face_id, str(err)
            return face_id, None

    outcomes = await asyncio.gather(*(_discard_one(fid) for fid in msg["face_ids"]))
    discarded: list[str] = []
    failed: list[dict[str, str]] = []
    for face_id, error in outcomes:
        if error is None:
            discarded.append(face_id)
        else:
            failed.append({"face_id": face_id, "error": error})

    connection.send_result(msg["id"], {"discarded": discarded, "failed": failed})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/faces/delete",
        vol.Optional("entry_id"): str,
        vol.Required("face_id"): str,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_faces_delete(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Permanently delete a face from the review queue."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        await entry.runtime_data.client.delete_face(msg["face_id"])
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(msg["id"], {"deleted": True, "face_id": msg["face_id"]})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/cameras/add",
        vol.Optional("entry_id"): str,
        vol.Required(CONF_NAME): str,
        vol.Optional(CONF_SOURCE_TYPE, default=SOURCE_TYPE_RTSP): vol.In(
            [SOURCE_TYPE_RTSP, SOURCE_TYPE_HA_CAMERA]
        ),
        vol.Optional(CONF_DETECT_URL): vol.Any(str, None),
        vol.Optional(CONF_RECORD_URL): vol.Any(str, None),
        vol.Optional(CONF_CAMERA_ENTITY_ID): vol.Any(str, None),
        vol.Optional(CONF_FPS, default=DEFAULT_FPS): vol.All(
            vol.Coerce(float), vol.Range(min=0.5, max=15.0)
        ),
        vol.Optional(CONF_FACE_FPS, default=DEFAULT_FACE_FPS): vol.All(
            vol.Coerce(float), vol.Range(min=1.0, max=15.0)
        ),
        vol.Optional(CONF_PERSON_CONFIDENCE, default=DEFAULT_PERSON_CONFIDENCE): vol.All(
            vol.Coerce(float), vol.Range(min=0.1, max=0.95)
        ),
        vol.Optional(CONF_MIN_FRAMES_ON, default=DEFAULT_MIN_FRAMES_ON): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=10)
        ),
        vol.Optional(CONF_OFF_DELAY_S, default=DEFAULT_OFF_DELAY_S): vol.All(
            vol.Coerce(float), vol.Range(min=1.0, max=120.0)
        ),
        vol.Optional(CONF_MOTION_THRESHOLD, default=DEFAULT_MOTION_THRESHOLD): vol.All(
            vol.Coerce(float), vol.Range(min=0.005, max=0.2)
        ),
        vol.Optional(CONF_HEARTBEAT_S, default=DEFAULT_HEARTBEAT_S): vol.All(
            vol.Coerce(float), vol.Range(min=1.0, max=60.0)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_cameras_add(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Add a new camera subentry and trigger entry reload/sync."""
    entry = _resolve_config_entry(hass, connection, msg)
    if entry is None:
        return

    camera_id, data, errors = build_camera_subentry_data(
        entry,
        name=msg[CONF_NAME],
        source_type=msg[CONF_SOURCE_TYPE],
        user_input=msg,
    )
    if errors:
        field, err_code = next(iter(errors.items()))
        connection.send_error(
            msg["id"],
            err_code,
            f"Invalid camera configuration ({field}: {err_code})",
        )
        return

    title = data[CONF_NAME]
    subentry = ConfigSubentry(
        data=MappingProxyType(data),
        subentry_type=SUBENTRY_TYPE_CAMERA,
        title=title,
        unique_id=camera_id,
    )
    should_reload = entry.state is ConfigEntryState.LOADED
    suppressed = False
    if should_reload and entry.update_listeners:
        suppress_next_reload(hass, entry.entry_id)
        suppressed = True
    try:
        hass.config_entries.async_add_subentry(entry, subentry)
    except ValueError as err:
        if suppressed:
            cancel_reload_suppression(hass, entry.entry_id)
        connection.send_error(msg["id"], "duplicate_camera", str(err))
        return

    # Await reload before returning so immediate follow-up WS calls see the new
    # camera cleanly instead of racing an asynchronous update-listener reload.
    if should_reload:
        await hass.config_entries.async_reload(entry.entry_id)

    connection.send_result(
        msg["id"],
        {
            "subentry_id": subentry.subentry_id,
            "camera_id": camera_id,
            "title": title,
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/cameras/set_enabled",
        vol.Optional("entry_id"): str,
        vol.Required("camera_id"): str,
        vol.Required("enabled"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_cameras_set_enabled(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Enable or disable continuous detection on a camera."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        await entry.runtime_data.hub.async_set_camera_enabled(
            msg["camera_id"],
            msg["enabled"],
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(
        msg["id"],
        {"camera_id": msg["camera_id"], "enabled": msg["enabled"]},
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/cameras/identify",
        vol.Optional("entry_id"): str,
        vol.Required("camera_id"): str,
        vol.Optional("duration_s", default=3.0): vol.All(
            vol.Coerce(float), vol.Range(min=0.5, max=15.0)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_cameras_identify(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Run on-demand best-shot face identification on a camera."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        results = await entry.runtime_data.client.identify(
            msg["camera_id"],
            duration_s=msg["duration_s"],
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    connection.send_result(
        msg["id"],
        {
            "camera_id": msg["camera_id"],
            "results": [item.to_dict() for item in results],
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/cameras/capture_sample",
        vol.Optional("entry_id"): str,
        vol.Required("camera_id"): str,
        vol.Required("person_id"): str,
        vol.Optional("duration_s", default=3.0): vol.All(
            vol.Coerce(float), vol.Range(min=0.5, max=15.0)
        ),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_cameras_capture_sample(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Capture a training sample directly from a live camera."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    try:
        sample = await entry.runtime_data.client.capture_sample(
            msg["camera_id"],
            msg["person_id"],
            duration_s=msg["duration_s"],
        )
    except (EngineConnectionError, EngineError) as err:
        _send_engine_error(connection, msg["id"], err)
        return

    payload = sample.to_dict()
    sample_img_id = extract_image_id(sample.image_url, sample.id)
    payload["image_url"] = sign_image_url(hass, entry.entry_id, "sample", sample_img_id)
    connection.send_result(msg["id"], payload)


@websocket_api.websocket_command(
    {
        vol.Required("type"): "ha_vision/subscribe",
        vol.Optional("entry_id"): str,
    }
)
@websocket_api.require_admin
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Subscribe to live hub state/persons/faces/connection change notifications."""
    entry = _resolve_entry(hass, connection, msg)
    if entry is None:
        return

    entry_id = entry.entry_id
    msg_id: int = msg["id"]

    @callback
    def _get_live_hub() -> HaVisionHub | None:
        current_entry = hass.config_entries.async_get_entry(entry_id)
        if current_entry is None or getattr(current_entry, "runtime_data", None) is None:
            return None
        return cast(HaVisionHub, current_entry.runtime_data.hub)

    @callback
    def _on_camera_state(camera_id: str | None = None) -> None:
        payload: dict[str, Any] = {"event": "camera_state", "camera_id": camera_id}
        live_hub = _get_live_hub()
        if live_hub is not None and camera_id is not None:
            payload["camera"] = _serialize_camera(
                hass,
                entry_id,
                camera_id,
                live_hub.get_camera_name(camera_id),
                live_hub.get_camera_state(camera_id),
            )
        connection.send_message(websocket_api.event_message(msg_id, payload))

    @callback
    def _on_persons_changed() -> None:
        connection.send_message(
            websocket_api.event_message(msg_id, {"event": "persons_changed"})
        )

    @callback
    def _on_faces_changed() -> None:
        connection.send_message(
            websocket_api.event_message(msg_id, {"event": "faces_changed"})
        )

    @callback
    def _on_connection_changed() -> None:
        live_hub = _get_live_hub()
        connected = live_hub.connected if live_hub is not None else False
        connection.send_message(
            websocket_api.event_message(
                msg_id,
                {"event": "connection_changed", "connected": connected},
            )
        )

    unsubs: list[Callable[[], None]] = [
        async_dispatcher_connect(hass, signal_camera_state(entry_id), _on_camera_state),
        async_dispatcher_connect(hass, signal_persons_changed(entry_id), _on_persons_changed),
        async_dispatcher_connect(hass, signal_faces_changed(entry_id), _on_faces_changed),
        async_dispatcher_connect(
            hass, signal_connection_changed(entry_id), _on_connection_changed
        ),
    ]

    @callback
    def _cleanup() -> None:
        for unsub in unsubs:
            unsub()
        unsubs.clear()

    connection.subscriptions[msg_id] = _cleanup
    connection.send_result(msg_id)
