"""Switch platform for HA Vision (per-camera options)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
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
    """Set up the switches of each configured camera."""
    hub = entry.runtime_data.hub
    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [
                HaVisionDetectionSwitch(entry, camera_id, camera_name),
                HaVisionAttentionSwitch(entry, camera_id, camera_name),
            ],
            config_subentry_id=subentry.subentry_id,
        )


class HaVisionCameraSwitch(HaVisionCameraEntity, SwitchEntity, ABC):
    """Switch controlling one option of a camera."""

    _key: str
    _require_camera_online = False

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_translation_key = self._key
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_{self._key}"

    @abstractmethod
    async def _async_apply(self, enabled: bool) -> None:
        """Send the new value to the engine."""

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the option."""
        await self._async_set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the option."""
        await self._async_set(False)

    async def _async_set(self, enabled: bool) -> None:
        try:
            await self._async_apply(enabled)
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


class HaVisionDetectionSwitch(HaVisionCameraSwitch):
    """Continuous detection on a camera."""

    _key = "detection"

    @property
    def is_on(self) -> bool:
        """Return True if detection is enabled on this camera."""
        return self.camera_state.enabled

    async def _async_apply(self, enabled: bool) -> None:
        await self._hub.async_set_camera_enabled(self._camera_id, enabled)


class HaVisionAttentionSwitch(HaVisionCameraSwitch):
    """Reports known people who keep looking at the camera (keeps the main stream open)."""

    _key = "attention"
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def is_on(self) -> bool:
        """Return True if gaze detection is enabled on this camera."""
        return self._hub.is_attention_enabled(self._camera_id)

    async def _async_apply(self, enabled: bool) -> None:
        await self._hub.async_set_camera_attention(self._camera_id, enabled)
