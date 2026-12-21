"""Switch platform for HA Vision (enable/disable camera detection)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import EngineConnectionError, EngineError
from .const import DOMAIN
from .entity import HaVisionCameraEntity
from .hub import HaVisionConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaVisionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up detection toggle switches for each configured camera."""
    hub = entry.runtime_data.hub
    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [HaVisionDetectionSwitch(entry, camera_id, camera_name)],
            config_subentry_id=subentry.subentry_id,
        )


class HaVisionDetectionSwitch(HaVisionCameraEntity, SwitchEntity):
    """Switch enabling or disabling continuous detection on a camera."""

    _attr_translation_key = "detection"
    _require_camera_online = False

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_detection"

    @property
    def is_on(self) -> bool:
        """Return True if detection is enabled on this camera."""
        return self.camera_state.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable detection on this camera."""
        await self._async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable detection on this camera."""
        await self._async_set_enabled(False)

    async def _async_set_enabled(self, enabled: bool) -> None:
        try:
            await self._hub.async_set_camera_enabled(self._camera_id, enabled)
        except EngineConnectionError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="engine_unreachable",
            ) from err
        except EngineError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="engine_error",
                translation_placeholders={"detail": err.message},
            ) from err
