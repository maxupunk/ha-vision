"""Sensor platform for HA Vision."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import signal_persons_changed
from .entity import (
    HaVisionCameraEntity,
    HaVisionPersonEntity,
    person_device_identifier,
)
from .hub import HaVisionConfigEntry
from .models import Person


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaVisionConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up camera and dynamic person sensors for HA Vision."""
    hub = entry.runtime_data.hub

    for camera_id, subentry in hub.get_camera_subentries().items():
        camera_name = hub.get_camera_name(camera_id)
        async_add_entities(
            [
                HaVisionPersonCountSensor(entry, camera_id, camera_name),
                HaVisionLastRecognizedFaceSensor(entry, camera_id, camera_name),
            ],
            config_subentry_id=subentry.subentry_id,
        )

    tracked_persons: dict[str, HaVisionPersonLastCameraSensor] = {}

    @callback
    def _sync_person_entities() -> None:
        """Add entities for new persons and remove entities for deleted persons."""
        current_persons = hub.persons

        # Add newly created persons
        new_entities: list[HaVisionPersonLastCameraSensor] = []
        for person_id, person in current_persons.items():
            if person_id not in tracked_persons:
                entity = HaVisionPersonLastCameraSensor(entry, person)
                tracked_persons[person_id] = entity
                new_entities.append(entity)
        if new_entities:
            async_add_entities(new_entities)

        # Remove deleted persons from registry and state machine
        removed_ids = [pid for pid in tracked_persons if pid not in current_persons]
        if removed_ids:
            ent_reg = er.async_get(hass)
            dev_reg = dr.async_get(hass)
            for person_id in removed_ids:
                entity = tracked_persons.pop(person_id)
                if entity.entity_id and ent_reg.async_get(entity.entity_id):
                    ent_reg.async_remove(entity.entity_id)
                elif entity.entity_id:
                    hass.async_create_task(entity.async_remove(force_remove=True))
                device = dev_reg.async_get_device_by_identifier(
                    person_device_identifier(entry.entry_id, person_id),
                    entry.entry_id,
                )
                if device is not None:
                    dev_reg.async_remove_device(device.id)

        # Keep device names in sync if a person was renamed
        dev_reg = dr.async_get(hass)
        for person_id, person in current_persons.items():
            device = dev_reg.async_get_device_by_identifier(
                person_device_identifier(entry.entry_id, person_id),
                entry.entry_id,
            )
            if device is not None and device.name != person.name:
                dev_reg.async_update_device(device.id, name=person.name)

    _sync_person_entities()
    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            signal_persons_changed(entry.entry_id),
            _sync_person_entities,
        )
    )


class HaVisionPersonCountSensor(HaVisionCameraEntity, SensorEntity):
    """Sensor reporting the number of people currently detected on a camera."""

    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_translation_key = "person_count"

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_person_count"

    @property
    def native_value(self) -> int:
        """Return current count of detected people."""
        return self.camera_state.person_count


class HaVisionLastRecognizedFaceSensor(HaVisionCameraEntity, SensorEntity):
    """Sensor reporting the last face recognized on a camera."""

    _attr_translation_key = "last_recognized_face"

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        super().__init__(entry, camera_id, camera_name)
        self._attr_unique_id = f"{entry.entry_id}_{camera_id}_last_recognized_face"

    @property
    def native_value(self) -> str | None:
        """Return recognized person name, 'unknown', or None if none yet."""
        last_face = self.camera_state.last_face
        if last_face is None:
            return None
        if last_face.known and last_face.person:
            return last_face.person
        return "unknown"

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return metadata about the last recognized face."""
        last_face = self.camera_state.last_face
        if last_face is None:
            return {}
        person_entity_id: str | None = None
        if last_face.person_id and last_face.person_id in self._hub.persons:
            person_entity_id = self._hub.persons[last_face.person_id].person_entity_id
        return {
            "confidence": round(last_face.confidence, 4),
            "timestamp": last_face.ts,
            "person_id": last_face.person_id,
            "person_entity_id": person_entity_id,
            "known": last_face.known,
            "face_id": last_face.face_id,
        }


class HaVisionPersonLastCameraSensor(HaVisionPersonEntity, SensorEntity):
    """Dynamic sensor reporting the last camera where a registered person was seen."""

    _attr_translation_key = "last_camera"

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        person: Person,
    ) -> None:
        super().__init__(entry, person)
        self._attr_unique_id = f"{entry.entry_id}_person_{person.id}_last_camera"

    @property
    def native_value(self) -> str | None:
        """Return the last camera name where this person was recognized."""
        sighting = self._hub.person_last_camera.get(self._person_id)
        if not sighting:
            return None
        return str(sighting["camera_name"])

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return sighting details and linked HA person entity."""
        sighting = self._hub.person_last_camera.get(self._person_id)
        person = self.person
        attrs: dict[str, Any] = {
            "person_id": self._person_id,
            "person_entity_id": person.person_entity_id if person else None,
        }
        if sighting:
            attrs["timestamp"] = sighting.get("ts")
            attrs["confidence"] = round(float(sighting.get("confidence", 0.0)), 4)
            attrs["camera_id"] = sighting.get("camera_id")
        return attrs
