"""Button platform for HA Vision (on-demand face identification)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up on-demand identify buttons for each configured camera."""
    hub = entry.runtime_data.hub
    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [HaVisionIdentifyButton(entry, camera_id, camera_name)],
            config_subentry_id=subentry.subentry_id,
        )


class HaVisionIdentifyButton(HaVisionCameraEntity, ButtonEntity):
    """Button triggering immediate best-shot face identification on a camera."""

    _attr_translation_key = "identify"

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_identify"

    async def async_press(self) -> None:
        """Trigger on-demand identification on this camera."""
        try:
            await self._hub.client.identify(self._camera_id)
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
