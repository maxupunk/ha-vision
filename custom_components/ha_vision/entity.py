"""Shared base entity classes for HA Vision."""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import (
    CAMERA_UNAVAILABLE_STATUSES,
    DOMAIN,
    signal_camera_state,
    signal_connection_changed,
    signal_persons_changed,
)
from .hub import HaVisionConfigEntry, HaVisionHub
from .models import CameraState, Person


def camera_device_identifier(entry_id: str, camera_id: str) -> tuple[str, str]:
    """Return unique DeviceRegistry identifier tuple for a camera."""
    return (DOMAIN, f"{entry_id}_cam_{camera_id}")


def person_device_identifier(entry_id: str, person_id: str) -> tuple[str, str]:
    """Return unique DeviceRegistry identifier tuple for a registered person."""
    return (DOMAIN, f"{entry_id}_person_{person_id}")


class HaVisionCameraEntity(Entity):
    """Base entity bound to a single HA Vision camera pipeline."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _require_camera_online: bool = True

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        camera_id: str,
        camera_name: str,
    ) -> None:
        self._entry = entry
        self._hub: HaVisionHub = entry.runtime_data.hub
        self._camera_id = camera_id
        self._camera_name = camera_name
        self._attr_device_info = DeviceInfo(
            identifiers={camera_device_identifier(entry.entry_id, camera_id)},
            name=camera_name,
            manufacturer="HA Vision",
            model="Camera Pipeline",
        )

    @property
    def camera_state(self) -> CameraState:
        """Return the latest cached state for this camera."""
        return self._hub.get_camera_state(self._camera_id)

    @property
    def available(self) -> bool:
        """Return True when the engine WS is connected and the camera is healthy."""
        if not self._hub.connected:
            return False
        if not self._require_camera_online:
            return True
        return self.camera_state.status not in CAMERA_UNAVAILABLE_STATUSES

    async def async_added_to_hass(self) -> None:
        """Subscribe to hub state and connection signals."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_camera_state(self._entry.entry_id),
                self._async_on_camera_state,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_connection_changed(self._entry.entry_id),
                self._async_on_connection_changed,
            )
        )

    @callback
    def _async_on_camera_state(self, camera_id: str | None = None) -> None:
        """Handle camera state dispatcher update."""
        if camera_id is not None and camera_id != self._camera_id:
            return
        self._handle_camera_update()

    @callback
    def _async_on_connection_changed(self) -> None:
        """Handle engine connection status change."""
        self.async_write_ha_state()

    @callback
    def _handle_camera_update(self) -> None:
        """Refresh entity state after a camera update (override in subclasses)."""
        self.async_write_ha_state()


class HaVisionPersonEntity(Entity):
    """Base entity bound to a registered person in HA Vision."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry: HaVisionConfigEntry,
        person: Person,
    ) -> None:
        self._entry = entry
        self._hub: HaVisionHub = entry.runtime_data.hub
        self._person_id = person.id
        self._attr_device_info = DeviceInfo(
            identifiers={person_device_identifier(entry.entry_id, person.id)},
            name=person.name,
            manufacturer="HA Vision",
            model="Person Profile",
        )

    @property
    def person(self) -> Person | None:
        """Return the latest Person record from the hub."""
        return self._hub.persons.get(self._person_id)

    @property
    def available(self) -> bool:
        """Return True when the hub is connected and the person still exists."""
        return self._hub.connected and self._person_id in self._hub.persons

    async def async_added_to_hass(self) -> None:
        """Subscribe to person, camera, and connection signals."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_camera_state(self._entry.entry_id),
                self._async_on_update,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_persons_changed(self._entry.entry_id),
                self._async_on_update,
            )
        )
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_connection_changed(self._entry.entry_id),
                self._async_on_update,
            )
        )

    @callback
    def _async_on_update(self, *_args: object) -> None:
        """Refresh entity state on any relevant hub update."""
        self.async_write_ha_state()
