"""WebSocket hub and runtime state coordinator for HA Vision."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import slugify

from .api import EngineClient, EngineConnectionError, EngineError
from .const import (
    CAMERA_STATUS_DISABLED,
    CAMERA_UNAVAILABLE_STATUSES,
    CONF_ATTENTION,
    CONF_CAMERA_ENTITY_ID,
    CONF_CAMERA_ID,
    CONF_DETECT_URL,
    CONF_ENABLED,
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
    EVENT_ATTENTION,
    EVENT_FACE_RECOGNIZED,
    EVENT_PERSON_DETECTED,
    SOURCE_TYPE_HA_CAMERA,
    SUBENTRY_TYPE_CAMERA,
    signal_camera_state,
    signal_connection_changed,
    signal_faces_changed,
    signal_persons_changed,
)
from .models import CameraConfig, CameraState, EngineConfig, LastFace, Person, VisionSettings
from .nvr_access import apply_shared_credentials, async_track_shared_credentials

_LOGGER = logging.getLogger(__name__)

_RECONNECT_INITIAL_DELAY_S = 1.0
_RECONNECT_MAX_DELAY_S = 30.0
_HA_CAMERA_RETRY_DELAYS_S: tuple[float, ...] = (15.0, 30.0, 60.0)
_HA_CAMERA_REFRESH_COOLDOWN_S: float = 60.0
_SUPPRESS_RELOAD_KEY = f"{DOMAIN}_suppress_reload"


def suppress_next_reload(hass: HomeAssistant, entry_id: str) -> None:
    """Suppress one pending _async_update_listener reload for entry_id."""
    counts: dict[str, int] = hass.data.setdefault(_SUPPRESS_RELOAD_KEY, {})
    counts[entry_id] = counts.get(entry_id, 0) + 1


def cancel_reload_suppression(hass: HomeAssistant, entry_id: str) -> None:
    """Decrement a pending reload suppression counter for entry_id."""
    counts: dict[str, int] | None = hass.data.get(_SUPPRESS_RELOAD_KEY)
    if not counts:
        return
    remaining = counts.get(entry_id, 0) - 1
    if remaining > 0:
        counts[entry_id] = remaining
    else:
        counts.pop(entry_id, None)


def consume_reload_suppression(hass: HomeAssistant, entry_id: str) -> bool:
    """Return True and consume one reload suppression if a reload should be skipped."""
    counts: dict[str, int] | None = hass.data.get(_SUPPRESS_RELOAD_KEY)
    if not counts or counts.get(entry_id, 0) <= 0:
        return False
    cancel_reload_suppression(hass, entry_id)
    return True


@dataclass(slots=True)
class HaVisionRuntimeData:
    """Runtime data stored on each HA Vision ConfigEntry."""

    client: EngineClient
    hub: HaVisionHub


type HaVisionConfigEntry = ConfigEntry[HaVisionRuntimeData]


async def _resolve_ha_camera_stream(hass: HomeAssistant, entity_id: str) -> str | None:
    """Resolve an RTSP/stream URL from a Home Assistant camera entity."""
    try:
        from homeassistant.components.camera import async_get_stream_source  # noqa: PLC0415
    except ImportError:
        _LOGGER.debug("Home Assistant camera component is not available")
        return None

    try:
        return await async_get_stream_source(hass, entity_id)
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Could not resolve stream source for %s: %s", entity_id, err)
        return None


def camera_id_from_subentry(subentry: ConfigSubentry) -> str:
    """Return the stable slug camera_id for a camera ConfigSubentry."""
    configured = subentry.data.get(CONF_CAMERA_ID)
    if isinstance(configured, str) and configured.strip():
        return configured.strip()
    name = str(subentry.data.get(CONF_NAME) or subentry.title or subentry.subentry_id)
    return slugify(name) or subentry.subentry_id


class HaVisionHub:
    """Manages the persistent WebSocket connection and state cache for one engine."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        client: EngineClient,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.client = client

        self.connected: bool = False
        self.cameras: dict[str, CameraState] = {}
        self.persons: dict[str, Person] = {}
        self.persons_synced: bool = False
        self.person_last_camera: dict[str, dict[str, Any]] = {}

        self._ws_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._ha_camera_urls: dict[str, str] = {}
        self._unresolved_ha_cameras: set[str] = set()
        self._ha_camera_retry_task: asyncio.Task[None] | None = None
        self._ha_camera_refresh_last_ts: dict[str, float] = {}
        self._ha_camera_refresh_tasks: dict[str, asyncio.Task[None]] = {}
        self._pushed_stream_urls: dict[str, tuple[str, str | None]] = {}

    @property
    def entry_id(self) -> str:
        """Return config entry ID."""
        return self.entry.entry_id

    def get_camera_subentries(self) -> dict[str, ConfigSubentry]:
        """Return mapping of camera_id -> ConfigSubentry for all camera subentries."""
        result: dict[str, ConfigSubentry] = {}
        for subentry in self.entry.subentries.values():
            if subentry.subentry_type == SUBENTRY_TYPE_CAMERA:
                result[camera_id_from_subentry(subentry)] = subentry
        return result

    def get_camera_name(self, camera_id: str) -> str:
        """Return human-readable camera name for a camera_id."""
        subentry = self.get_camera_subentries().get(camera_id)
        if subentry is not None:
            return str(subentry.data.get(CONF_NAME) or subentry.title or camera_id)
        return camera_id

    def get_camera_state(self, camera_id: str) -> CameraState:
        """Return cached CameraState, creating a default entry if absent."""
        state = self.cameras.get(camera_id)
        if state is None:
            state = CameraState(camera_id=camera_id)
            self.cameras[camera_id] = state
        return state

    async def async_start(self) -> None:
        """Start the background WebSocket listener task."""
        if self._ws_task is not None and not self._ws_task.done():
            return
        self._stop_event.clear()

        # Seed default camera states from configured subentries.
        for cam_id, subentry in self.get_camera_subentries().items():
            self.cameras.setdefault(
                cam_id,
                CameraState(
                    camera_id=cam_id,
                    enabled=bool(subentry.data.get(CONF_ENABLED, True)),
                ),
            )

        # Initial persons fetch (non-fatal if transiently unavailable).
        try:
            await self.async_refresh_persons()
        except (EngineConnectionError, EngineError) as err:
            _LOGGER.debug("Initial persons fetch failed: %s", err)

        self._ws_task = self.entry.async_create_background_task(
            self.hass,
            self._ws_loop(),
            name=f"{DOMAIN}_ws_{self.entry_id}",
        )
        if self._unresolved_ha_cameras:
            self._schedule_ha_camera_retry()

    async def async_stop(self) -> None:
        """Stop the background WebSocket listener and retry tasks cleanly."""
        self._stop_event.set()
        tasks_to_cancel: list[asyncio.Task[None]] = []
        if self._ws_task is not None:
            tasks_to_cancel.append(self._ws_task)
            self._ws_task = None
        if self._ha_camera_retry_task is not None:
            tasks_to_cancel.append(self._ha_camera_retry_task)
            self._ha_camera_retry_task = None
        if self._ha_camera_refresh_tasks:
            tasks_to_cancel.extend(self._ha_camera_refresh_tasks.values())
            self._ha_camera_refresh_tasks.clear()
        for task in tasks_to_cancel:
            task.cancel()
        for task in tasks_to_cancel:
            with suppress(asyncio.CancelledError):
                await task
        if self.connected:
            self.connected = False
            async_dispatcher_send(self.hass, signal_connection_changed(self.entry_id))

    async def async_refresh_persons(self) -> list[Person]:
        """Fetch latest person list from engine and update local cache."""
        persons = await self.client.list_persons()
        self.persons = {person.id: person for person in persons}
        self.persons_synced = True
        # Clean up stale sightings for deleted persons.
        for pid in list(self.person_last_camera):
            if pid not in self.persons:
                self.person_last_camera.pop(pid, None)
        return persons

    def _rtsp_urls(self, data: Mapping[str, Any]) -> tuple[str, str | None]:
        """Return the detect and record URLs of an RTSP camera with the shared NVR login."""
        detect_url = str(data.get(CONF_DETECT_URL, "")).strip()
        record_url = str(data.get(CONF_RECORD_URL) or "").strip()
        return (
            apply_shared_credentials(self.hass, detect_url),
            apply_shared_credentials(self.hass, record_url) or None,
        )

    async def async_build_engine_config(
        self,
        *,
        prefetched_ha_urls: dict[str, str] | None = None,
    ) -> EngineConfig:
        """Build EngineConfig from entry options and camera subentries."""
        settings = VisionSettings.from_dict(dict(self.entry.options))
        cameras: list[CameraConfig] = []
        resolved_ha_urls: dict[str, str] = {}
        unresolved_ha_cameras: set[str] = set()

        for cam_id, subentry in self.get_camera_subentries().items():
            data = subentry.data
            name = str(data.get(CONF_NAME) or subentry.title or cam_id)
            source_type = str(data.get(CONF_SOURCE_TYPE, "rtsp"))

            detect_url: str | None = None
            record_url: str | None = None
            if source_type == SOURCE_TYPE_HA_CAMERA:
                entity_id = str(data.get(CONF_CAMERA_ENTITY_ID, ""))
                if prefetched_ha_urls and cam_id in prefetched_ha_urls:
                    detect_url = prefetched_ha_urls[cam_id]
                elif entity_id:
                    detect_url = await _resolve_ha_camera_stream(self.hass, entity_id)
                if not detect_url:
                    unresolved_ha_cameras.add(cam_id)
                    _LOGGER.warning(
                        "Skipping camera %s (%s): could not obtain stream URL from %s",
                        name,
                        cam_id,
                        entity_id,
                    )
                    continue
                resolved_ha_urls[cam_id] = detect_url
            else:
                detect_url, record_url = self._rtsp_urls(data)
                if not detect_url:
                    _LOGGER.warning("Skipping camera %s (%s): empty detect_url", name, cam_id)
                    continue

            existing_state = self.cameras.get(cam_id)
            enabled = (
                existing_state.enabled
                if existing_state is not None
                else bool(data.get(CONF_ENABLED, True))
            )

            cameras.append(
                CameraConfig(
                    id=cam_id,
                    name=name,
                    detect_url=detect_url,
                    record_url=record_url,
                    fps=float(data.get(CONF_FPS, DEFAULT_FPS)),
                    face_fps=float(data.get(CONF_FACE_FPS, DEFAULT_FACE_FPS)),
                    enabled=enabled,
                    person_confidence=float(
                        data.get(CONF_PERSON_CONFIDENCE, DEFAULT_PERSON_CONFIDENCE)
                    ),
                    min_frames_on=int(data.get(CONF_MIN_FRAMES_ON, DEFAULT_MIN_FRAMES_ON)),
                    off_delay_s=float(data.get(CONF_OFF_DELAY_S, DEFAULT_OFF_DELAY_S)),
                    motion_threshold=float(
                        data.get(CONF_MOTION_THRESHOLD, DEFAULT_MOTION_THRESHOLD)
                    ),
                    heartbeat_s=float(data.get(CONF_HEARTBEAT_S, DEFAULT_HEARTBEAT_S)),
                    attention=bool(data.get(CONF_ATTENTION, False)),
                )
            )

        self._ha_camera_urls = resolved_ha_urls
        self._unresolved_ha_cameras = unresolved_ha_cameras
        return EngineConfig(settings=settings, cameras=cameras)

    async def async_push_config(
        self,
        *,
        prefetched_ha_urls: dict[str, str] | None = None,
    ) -> EngineConfig:
        """Build and push full configuration to the engine."""
        config = await self.async_build_engine_config(prefetched_ha_urls=prefetched_ha_urls)
        saved = await self.client.put_config(config)
        self._pushed_stream_urls = {
            cam.id: (cam.detect_url, cam.record_url) for cam in config.cameras
        }

        # Ensure camera cache contains all pushed cameras and drops removed ones.
        configured_ids = {cam.id for cam in config.cameras}
        for cam in config.cameras:
            state = self.cameras.setdefault(
                cam.id,
                CameraState(camera_id=cam.id, enabled=cam.enabled),
            )
            state.enabled = cam.enabled
        for cam_id in list(self.cameras):
            if cam_id not in configured_ids and cam_id not in self.get_camera_subentries():
                self.cameras.pop(cam_id, None)

        if self._unresolved_ha_cameras and self._ws_task is not None and not self._ws_task.done():
            self._schedule_ha_camera_retry()

        async_dispatcher_send(self.hass, signal_camera_state(self.entry_id))
        return saved

    @callback
    def async_shared_credentials_changed(self) -> None:
        """Reload to push the configuration again if the shared NVR login changed any stream URL."""
        subentries = self.get_camera_subentries()
        if any(
            self._rtsp_urls(subentries[cam_id].data) != urls
            for cam_id, urls in self._pushed_stream_urls.items()
            if cam_id in subentries
            and subentries[cam_id].data.get(CONF_SOURCE_TYPE) != SOURCE_TYPE_HA_CAMERA
        ):
            # Reloading reuses the setup retries if the engine is unreachable right now.
            self.hass.config_entries.async_schedule_reload(self.entry_id)

    @callback
    def async_track_shared_credentials(self) -> None:
        """Follow changes to the NVR login while the entry is loaded."""
        self.entry.async_on_unload(
            async_track_shared_credentials(self.hass, self.async_shared_credentials_changed)
        )

    def _schedule_ha_camera_retry(self) -> None:
        """Schedule bounded background retries for unresolved HA camera stream sources."""
        if self._stop_event.is_set() or not self._unresolved_ha_cameras:
            return
        if self._ha_camera_retry_task is not None and not self._ha_camera_retry_task.done():
            return
        self._ha_camera_retry_task = self.entry.async_create_background_task(
            self.hass,
            self._ha_camera_retry_loop(),
            name=f"{DOMAIN}_ha_cam_retry_{self.entry_id}",
        )

    async def _ha_camera_retry_loop(self) -> None:
        """Retry resolving HA camera stream URLs after startup with bounded backoff."""
        try:
            for delay in _HA_CAMERA_RETRY_DELAYS_S:
                if self._stop_event.is_set() or not self._unresolved_ha_cameras:
                    return
                try:
                    await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                    return
                except TimeoutError:
                    pass
                if self._stop_event.is_set() or not self._unresolved_ha_cameras:
                    return

                subentries = self.get_camera_subentries()
                resolved_now: dict[str, str] = {}
                for cam_id in list(self._unresolved_ha_cameras):
                    sub = subentries.get(cam_id)
                    if sub is None:
                        self._unresolved_ha_cameras.discard(cam_id)
                        continue
                    entity_id = str(sub.data.get(CONF_CAMERA_ENTITY_ID, ""))
                    if not entity_id:
                        self._unresolved_ha_cameras.discard(cam_id)
                        continue
                    url = await _resolve_ha_camera_stream(self.hass, entity_id)
                    if url:
                        resolved_now[cam_id] = url

                if resolved_now:
                    try:
                        await self.async_push_config(prefetched_ha_urls=resolved_now)
                    except (EngineConnectionError, EngineError) as err:
                        _LOGGER.warning(
                            "Failed to push config after HA camera stream retry: %s", err
                        )
                    if not self._unresolved_ha_cameras:
                        return
        finally:
            self._ha_camera_retry_task = None

    def _maybe_schedule_ha_camera_refresh(self, camera_id: str) -> None:
        """Re-resolve stream URL for an HA camera on offline/error with cooldown."""
        if self._stop_event.is_set():
            return
        subentry = self.get_camera_subentries().get(camera_id)
        if subentry is None or subentry.data.get(CONF_SOURCE_TYPE) != SOURCE_TYPE_HA_CAMERA:
            return
        entity_id = str(subentry.data.get(CONF_CAMERA_ENTITY_ID, ""))
        if not entity_id:
            return
        now = time.monotonic()
        last_ts = self._ha_camera_refresh_last_ts.get(camera_id)
        if last_ts is not None and (now - last_ts) < _HA_CAMERA_REFRESH_COOLDOWN_S:
            return
        existing_task = self._ha_camera_refresh_tasks.get(camera_id)
        if existing_task is not None and not existing_task.done():
            return
        self._ha_camera_refresh_last_ts[camera_id] = now
        self._ha_camera_refresh_tasks[camera_id] = self.entry.async_create_background_task(
            self.hass,
            self._async_refresh_ha_camera_stream(camera_id, entity_id),
            name=f"{DOMAIN}_ha_cam_refresh_{self.entry_id}_{camera_id}",
        )

    async def _async_refresh_ha_camera_stream(self, camera_id: str, entity_id: str) -> None:
        """Resolve latest stream URL for camera_id and push config if it changed."""
        try:
            new_url = await _resolve_ha_camera_stream(self.hass, entity_id)
            if not new_url:
                return
            if new_url == self._ha_camera_urls.get(camera_id):
                return
            _LOGGER.info(
                "Stream URL changed for HA camera %s (%s); pushing updated config",
                camera_id,
                entity_id,
            )
            await self.async_push_config(prefetched_ha_urls={camera_id: new_url})
        except asyncio.CancelledError:
            raise
        except (EngineConnectionError, EngineError) as err:
            _LOGGER.warning("Failed to push refreshed stream URL for %s: %s", camera_id, err)
        finally:
            self._ha_camera_refresh_tasks.pop(camera_id, None)

    def _persist_camera_option(self, camera_id: str, key: str, value: bool) -> None:
        """Persist a toggle into the camera ConfigSubentry without reloading."""
        subentry = self.get_camera_subentries().get(camera_id)
        if subentry is None or subentry.data.get(key) is value:
            return
        updated_data = {**subentry.data, key: value}
        has_listener = bool(self.entry.update_listeners)
        if has_listener:
            suppress_next_reload(self.hass, self.entry_id)
        try:
            changed = self.hass.config_entries.async_update_subentry(
                self.entry,
                subentry,
                data=updated_data,
            )
        except Exception:  # noqa: BLE001
            if has_listener:
                cancel_reload_suppression(self.hass, self.entry_id)
            _LOGGER.debug("Could not persist %s for camera %s", key, camera_id, exc_info=True)
            return
        if has_listener and not changed:
            cancel_reload_suppression(self.hass, self.entry_id)

    def is_attention_enabled(self, camera_id: str) -> bool:
        """Return True when the camera reports known people who keep looking at it."""
        subentry = self.get_camera_subentries().get(camera_id)
        return subentry is not None and bool(subentry.data.get(CONF_ATTENTION, False))

    async def async_set_camera_attention(self, camera_id: str, enabled: bool) -> None:
        """Toggle gaze detection, which the engine applies without restarting the camera."""
        previous = self.is_attention_enabled(camera_id)
        self._persist_camera_option(camera_id, CONF_ATTENTION, enabled)
        try:
            await self.async_push_config()
        except EngineConnectionError, EngineError:
            self._persist_camera_option(camera_id, CONF_ATTENTION, previous)
            raise

    async def async_set_camera_enabled(self, camera_id: str, enabled: bool) -> None:
        """Toggle camera enabled state on engine, persist to subentry, and update local cache."""
        await self.client.set_camera_enabled(camera_id, enabled)
        self._persist_camera_option(camera_id, CONF_ENABLED, enabled)
        state = self.get_camera_state(camera_id)
        state.enabled = enabled
        if not enabled:
            state.status = CAMERA_STATUS_DISABLED
            state.occupancy = False
            state.person_count = 0
        async_dispatcher_send(self.hass, signal_camera_state(self.entry_id), camera_id)

    async def _ws_loop(self) -> None:
        """Maintain WebSocket connection with exponential backoff."""
        delay = _RECONNECT_INITIAL_DELAY_S

        while not self._stop_event.is_set():
            try:
                async for message in self.client.ws_messages():
                    if not self.connected:
                        self.connected = True
                        delay = _RECONNECT_INITIAL_DELAY_S
                        async_dispatcher_send(
                            self.hass, signal_connection_changed(self.entry_id)
                        )
                    await self.async_handle_message(message)
            except asyncio.CancelledError:
                raise
            except (EngineConnectionError, EngineError) as err:
                _LOGGER.warning("HA Vision WebSocket disconnected: %s", err)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Unexpected error in HA Vision WebSocket loop")

            if self.connected:
                self.connected = False
                async_dispatcher_send(self.hass, signal_connection_changed(self.entry_id))

            if self._stop_event.is_set():
                break

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=delay)
                break
            except TimeoutError:
                delay = min(delay * 2.0, _RECONNECT_MAX_DELAY_S)

    async def async_handle_message(self, msg: dict[str, Any]) -> None:
        """Process a single JSON message from the engine WebSocket."""
        msg_type = msg.get("type")

        if msg_type == "snapshot":
            raw_cameras = msg.get("cameras")
            if isinstance(raw_cameras, dict):
                for cam_id, cam_data in raw_cameras.items():
                    if isinstance(cam_data, dict):
                        cam_state = CameraState.from_dict(cam_id, cam_data)
                        self.cameras[cam_id] = cam_state
                        last_face = cam_state.last_face
                        if last_face is not None and last_face.known and last_face.person_id:
                            existing = self.person_last_camera.get(last_face.person_id)
                            if existing is None or last_face.ts >= float(existing.get("ts", 0.0)):
                                self.person_last_camera[last_face.person_id] = {
                                    "camera_id": cam_id,
                                    "camera_name": self.get_camera_name(cam_id),
                                    "ts": last_face.ts,
                                    "confidence": last_face.confidence,
                                }
            try:
                await self.async_refresh_persons()
            except (EngineConnectionError, EngineError) as err:
                _LOGGER.debug("Failed to refresh persons on WS snapshot: %s", err)
            async_dispatcher_send(self.hass, signal_camera_state(self.entry_id))
            async_dispatcher_send(self.hass, signal_persons_changed(self.entry_id))
            return

        if msg_type == "state":
            camera_id = msg.get("camera")
            if not isinstance(camera_id, str):
                return
            state = self.get_camera_state(camera_id)
            state.occupancy = bool(msg.get("occupancy", False))
            state.person_count = int(msg.get("person_count", 0))
            if "ts" in msg and msg["ts"] is not None:
                state.last_state_ts = float(msg["ts"])
            if "last_person_ts" in msg and msg["last_person_ts"] is not None:
                state.last_person_ts = float(msg["last_person_ts"])
            if "last_face_ts" in msg and msg["last_face_ts"] is not None:
                state.last_face_ts = float(msg["last_face_ts"])
            async_dispatcher_send(self.hass, signal_camera_state(self.entry_id), camera_id)
            return

        if msg_type == "person_detected":
            camera_id = msg.get("camera")
            if not isinstance(camera_id, str):
                return
            ts = float(msg.get("ts", 0.0))
            count = int(msg.get("count", 0))
            state = self.get_camera_state(camera_id)
            state.last_person_ts = ts
            state.person_count = count
            state.occupancy = count > 0 or state.occupancy
            self.hass.bus.async_fire(
                EVENT_PERSON_DETECTED,
                {
                    "camera": camera_id,
                    "count": count,
                    "timestamp": ts,
                },
            )
            async_dispatcher_send(self.hass, signal_camera_state(self.entry_id), camera_id)
            return

        if msg_type == "face_recognized":
            camera_id = msg.get("camera")
            if not isinstance(camera_id, str):
                return
            last_face = LastFace.from_dict(msg)
            state = self.get_camera_state(camera_id)
            state.last_face = last_face
            state.last_face_ts = last_face.ts
            if last_face.known and last_face.person_id:
                self.person_last_camera[last_face.person_id] = {
                    "camera_id": camera_id,
                    "camera_name": self.get_camera_name(camera_id),
                    "ts": last_face.ts,
                    "confidence": last_face.confidence,
                }
            self.hass.bus.async_fire(
                EVENT_FACE_RECOGNIZED,
                {
                    "camera": camera_id,
                    "person_id": last_face.person_id,
                    "person": last_face.person,
                    "confidence": last_face.confidence,
                    "known": last_face.known,
                    "face_id": last_face.face_id,
                    "timestamp": last_face.ts,
                },
            )
            async_dispatcher_send(self.hass, signal_camera_state(self.entry_id), camera_id)
            return

        if msg_type == "attention":
            camera_id = msg.get("camera")
            if not isinstance(camera_id, str):
                return
            self.hass.bus.async_fire(
                EVENT_ATTENTION,
                {
                    "camera": camera_id,
                    "person_id": msg.get("person_id"),
                    "person": msg.get("person"),
                    "confidence": msg.get("confidence"),
                    "timestamp": msg.get("ts"),
                },
            )
            return

        if msg_type == "camera_status":
            camera_id = msg.get("camera")
            if not isinstance(camera_id, str):
                return
            status = str(msg.get("status", "starting"))
            error = msg.get("error")
            state = self.get_camera_state(camera_id)
            state.status = status
            state.error = str(error) if error is not None else None
            if status == CAMERA_STATUS_DISABLED:
                state.enabled = False
                state.occupancy = False
                state.person_count = 0
            elif status in ("starting", "online"):
                state.enabled = True
            async_dispatcher_send(self.hass, signal_camera_state(self.entry_id), camera_id)
            if status in CAMERA_UNAVAILABLE_STATUSES:
                self._maybe_schedule_ha_camera_refresh(camera_id)
            return

        if msg_type == "persons_changed":
            try:
                await self.async_refresh_persons()
            except (EngineConnectionError, EngineError) as err:
                _LOGGER.warning("Failed to refresh persons after persons_changed: %s", err)
            async_dispatcher_send(self.hass, signal_persons_changed(self.entry_id))
            return

        if msg_type == "faces_changed":
            async_dispatcher_send(self.hass, signal_faces_changed(self.entry_id))
            return

        _LOGGER.debug("Ignoring unknown HA Vision WS message type: %s", msg_type)
