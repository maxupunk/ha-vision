"""Image platform for HA Vision (latest person snapshot and face crop)."""

from __future__ import annotations

import logging
from typing import Literal

from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .api import EngineConnectionError, EngineError
from .entity import HaVisionCameraEntity
from .hub import HaVisionConfigEntry

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaVisionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up latest person and latest face image entities per camera."""
    hub = entry.runtime_data.hub
    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [
                HaVisionCameraImageEntity(hass, entry, camera_id, camera_name, "person"),
                HaVisionCameraImageEntity(hass, entry, camera_id, camera_name, "face"),
            ],
            config_subentry_id=subentry.subentry_id,
        )


class HaVisionCameraImageEntity(HaVisionCameraEntity, ImageEntity):
    """Image entity serving the latest person snapshot or face crop for a camera."""

    _attr_content_type = "image/jpeg"

    def __init__(
        self,
        hass: HomeAssistant,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
        kind: Literal["person", "face"],
    ) -> None:
        HaVisionCameraEntity.__init__(self, entry, camera_id, camera_name)
        ImageEntity.__init__(self, hass)
        self._kind: Literal["person", "face"] = kind
        self._attr_translation_key = f"last_{kind}"
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_last_{kind}"
        self._last_ts: float | None = None
        self._last_available: bool | None = None
        self._sync_timestamp_from_state()

    async def async_added_to_hass(self) -> None:
        """Subscribe to hub updates and record initial availability."""
        await super().async_added_to_hass()
        self._last_available = self.available

    def _current_event_ts(self) -> float | None:
        """Return timestamp of the latest relevant detection event."""
        state = self.camera_state
        if self._kind == "person":
            return state.last_person_ts
        if state.last_face_ts is not None:
            return state.last_face_ts
        if state.last_face is not None:
            return state.last_face.ts
        return None

    def _sync_timestamp_from_state(self) -> bool:
        """Update image_last_updated when timestamp changes or resets to None."""
        ts = self._current_event_ts()
        if ts is None:
            if self._last_ts is not None:
                self._last_ts = None
                self._attr_image_last_updated = None
                return True
            return False
        if ts != self._last_ts:
            self._last_ts = ts
            self._attr_image_last_updated = (
                dt_util.utc_from_timestamp(ts) if ts > 0 else dt_util.utcnow()
            )
            return True
        return False

    @callback
    def _handle_camera_update(self) -> None:
        """Refresh entity state only when image timestamp or availability changed."""
        ts_changed = self._sync_timestamp_from_state()
        avail = self.available
        avail_changed = self._last_available is None or avail != self._last_available
        if ts_changed or avail_changed:
            self._last_available = avail
            self.async_write_ha_state()

    @callback
    def _async_on_connection_changed(self) -> None:
        """Write state only when availability actually changed."""
        avail = self.available
        if self._last_available is None or avail != self._last_available:
            self._last_available = avail
            self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Fetch latest JPEG bytes from the HA Vision engine."""
        try:
            return await self._hub.client.get_camera_image(self._camera_id, self._kind)
        except (EngineConnectionError, EngineError) as err:
            _LOGGER.debug(
                "Could not fetch %s image for camera %s: %s",
                self._kind,
                self._camera_id,
                err,
            )
            return None
