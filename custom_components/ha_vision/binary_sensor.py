"""Binary sensor platform for HA Vision."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import HaVisionCameraEntity
from .hub import HaVisionConfigEntry


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaVisionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up HA Vision binary sensors for each configured camera subentry."""
    hub = entry.runtime_data.hub
    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [HaVisionPersonOccupancyBinarySensor(entry, camera_id, camera_name)],
            config_subentry_id=subentry.subentry_id,
        )


class HaVisionPersonOccupancyBinarySensor(HaVisionCameraEntity, BinarySensorEntity):
    """Binary sensor indicating whether a person is currently detected on a camera."""

    _attr_device_class = BinarySensorDeviceClass.OCCUPANCY
    _attr_translation_key = "person_occupancy"

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_person_occupancy"

    @property
    def is_on(self) -> bool:
        """Return True when human occupancy is active."""
        return self.camera_state.occupancy
