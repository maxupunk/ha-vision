"""Services and shared camera/person resolution helpers for HA Vision."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import (
    area_registry as ar,
    config_validation as cv,
    device_registry as dr,
    entity_registry as er,
)
from homeassistant.helpers.typing import VolDictType
from homeassistant.util import slugify
import voluptuous as vol

from .api import EngineConnectionError, EngineError
from .const import DOMAIN, SERVICE_CAPTURE_SAMPLE, SERVICE_IDENTIFY, SERVICE_LABEL_GAZE
from .entity import camera_device_identifier
from .hub import HaVisionConfigEntry
from .models import Person

ATTR_CAMERA = "camera"
ATTR_PERSON = "person"
ATTR_DURATION_S = "duration_s"
ATTR_TIMESTAMP = "timestamp"
ATTR_INTENDED = "intended"

_QUERY_FILLER_SLUGS: frozenset[str] = frozenset(
    {
        slugify(word)
        for word in (
            "camera",
            "câmera",
            "da",
            "do",
            "de",
            "na",
            "no",
            "em",
            "the",
            "in",
            "at",
            "on",
        )
    }
)
_MIN_PARTIAL_TOKEN_LEN = 3

_CAMERA_FIELDS: VolDictType = {
    vol.Optional(ATTR_CAMERA): cv.string,
    vol.Optional("entity_id"): cv.entity_ids,
    vol.Optional("device_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("area_id"): vol.All(cv.ensure_list, [cv.string]),
}
_DURATION_FIELD: VolDictType = {
    vol.Optional(ATTR_DURATION_S, default=3.0): vol.All(
        vol.Coerce(float), vol.Range(min=0.5, max=15.0)
    ),
}
SERVICE_IDENTIFY_SCHEMA = vol.Schema({**_CAMERA_FIELDS, **_DURATION_FIELD}, extra=vol.ALLOW_EXTRA)
SERVICE_CAPTURE_SAMPLE_SCHEMA = vol.Schema(
    {**_CAMERA_FIELDS, **_DURATION_FIELD, vol.Required(ATTR_PERSON): cv.string},
    extra=vol.ALLOW_EXTRA,
)
SERVICE_LABEL_GAZE_SCHEMA = vol.Schema(
    {
        **_CAMERA_FIELDS,
        vol.Required(ATTR_TIMESTAMP): vol.Coerce(float),
        vol.Required(ATTR_INTENDED): cv.boolean,
    },
    extra=vol.ALLOW_EXTRA,
)


def _clean_query_slug(text: str) -> str:
    """Slugify *text* and strip common pt-BR/en filler words."""
    raw_slug = slugify(text)
    if not raw_slug:
        return ""
    tokens = [tok for tok in raw_slug.split("_") if tok and tok not in _QUERY_FILLER_SLUGS]
    return "_".join(tokens)


def _matches_partial(query_clean: str, target_raw: str) -> bool:
    """Check bidirectional substring match when both query and target are >= 3 chars."""
    if len(query_clean) < _MIN_PARTIAL_TOKEN_LEN:
        return False
    for target in (slugify(target_raw), _clean_query_slug(target_raw)):
        if len(target) >= _MIN_PARTIAL_TOKEN_LEN and (
            query_clean in target or target in query_clean
        ):
            return True
    return False


def get_loaded_entries(hass: HomeAssistant) -> list[HaVisionConfigEntry]:
    """Return all currently loaded HA Vision config entries."""
    return [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    ]


def _extract_camera_from_device(
    device: dr.DeviceEntry,
    entries_by_id: dict[str, HaVisionConfigEntry],
) -> tuple[HaVisionConfigEntry, str, str] | None:
    """Resolve (entry, camera_id, camera_name) from a HA Vision camera device."""
    for domain, ident in device.identifiers:
        if domain != DOMAIN or "_cam_" not in ident:
            continue
        entry_id, camera_id = ident.split("_cam_", 1)
        entry = entries_by_id.get(entry_id)
        if entry is not None:
            return entry, camera_id, entry.runtime_data.hub.get_camera_name(camera_id)
    return None


def resolve_camera(
    hass: HomeAssistant,
    *,
    camera_query: str | None = None,
    entity_ids: list[str] | None = None,
    device_ids: list[str] | None = None,
    area_ids: list[str] | None = None,
) -> tuple[HaVisionConfigEntry, str, str] | None:
    """Resolve a camera by target entity/device/area or by name/slug/area query."""
    entries = get_loaded_entries(hass)
    if not entries:
        return None
    entries_by_id = {entry.entry_id: entry for entry in entries}

    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    area_reg = ar.async_get(hass)

    # 1. Explicit target entity_id
    for entity_id in entity_ids or []:
        ent_entry = ent_reg.async_get(entity_id)
        if ent_entry and ent_entry.device_id:
            device = dev_reg.async_get(ent_entry.device_id)
            if device:
                found = _extract_camera_from_device(device, entries_by_id)
                if found:
                    return found

    # 2. Explicit target device_id
    for device_id in device_ids or []:
        device = dev_reg.async_get(device_id)
        if device:
            found = _extract_camera_from_device(device, entries_by_id)
            if found:
                return found

    # 3. Explicit target area_id
    for area_id in area_ids or []:
        for entry in entries:
            hub = entry.runtime_data.hub
            for camera_id in hub.get_camera_subentries():
                device = dev_reg.async_get_device_by_identifier(
                    camera_device_identifier(entry.entry_id, camera_id),
                    entry.entry_id,
                )
                if device and device.area_id == area_id:
                    return entry, camera_id, hub.get_camera_name(camera_id)

    # 4. Text query matching camera_id, camera display name, or device area name/aliases
    if not camera_query:
        return None

    query_raw = camera_query.strip()
    query_cf = query_raw.casefold()
    query_slug = slugify(query_raw)
    query_clean = _clean_query_slug(query_raw)

    # Pass 4a: exact match on camera_id, camera_name, or slug (including filler-stripped slug)
    candidates: list[tuple[HaVisionConfigEntry, str, str, list[str]]] = []
    for entry in entries:
        hub = entry.runtime_data.hub
        all_cam_ids = list(hub.get_camera_subentries().keys())
        for cam_id in hub.cameras:
            if cam_id not in all_cam_ids:
                all_cam_ids.append(cam_id)

        for cam_id in all_cam_ids:
            cam_name = hub.get_camera_name(cam_id)
            device = dev_reg.async_get_device_by_identifier(
                camera_device_identifier(entry.entry_id, cam_id),
                entry.entry_id,
            )
            area_labels: list[str] = []
            if device and device.area_id:
                area = area_reg.async_get_area(device.area_id)
                if area:
                    if area.name:
                        area_labels.append(area.name)
                    for alias in sorted(area.aliases or ()):
                        clean_alias = alias.strip()
                        if clean_alias:
                            area_labels.append(clean_alias)
            candidates.append((entry, cam_id, cam_name, area_labels))

            cam_slug = slugify(cam_name)
            cam_clean = _clean_query_slug(cam_name)
            if (
                cam_id.casefold() == query_cf
                or (query_slug and cam_id == query_slug)
                or cam_name.casefold() == query_cf
                or (query_slug and cam_slug == query_slug)
                or (
                    len(query_clean) >= _MIN_PARTIAL_TOKEN_LEN
                    and query_clean in (cam_id, cam_slug, cam_clean)
                )
            ):
                return entry, cam_id, cam_name

    # Pass 4b: exact match on HA Area name or alias
    for entry, cam_id, cam_name, area_labels in candidates:
        for label in area_labels:
            label_slug = slugify(label)
            label_clean = _clean_query_slug(label)
            if (
                label.casefold() == query_cf
                or (query_slug and label_slug == query_slug)
                or (
                    len(query_clean) >= _MIN_PARTIAL_TOKEN_LEN
                    and query_clean in (label_slug, label_clean)
                )
            ):
                return entry, cam_id, cam_name

    # Pass 4c: partial match after stripping pt-BR/en filler words (token len >= 3, bidirectional)
    if len(query_clean) >= _MIN_PARTIAL_TOKEN_LEN:
        for entry, cam_id, cam_name, area_labels in candidates:
            if _matches_partial(query_clean, cam_id) or _matches_partial(query_clean, cam_name):
                return entry, cam_id, cam_name
            for label in area_labels:
                if _matches_partial(query_clean, label):
                    return entry, cam_id, cam_name

    return None


async def resolve_person(entry: HaVisionConfigEntry, person_query: str) -> Person | None:
    """Resolve a person by ID or display name, refreshing from engine if needed."""
    hub = entry.runtime_data.hub
    query_raw = person_query.strip()
    query_cf = query_raw.casefold()
    query_slug = slugify(query_raw)

    def _find() -> Person | None:
        if query_raw in hub.persons:
            return hub.persons[query_raw]
        for person in hub.persons.values():
            if person.name.casefold() == query_cf:
                return person
        if query_slug:
            for person in hub.persons.values():
                if slugify(person.name) == query_slug:
                    return person
        return None

    found = _find()
    if found is not None:
        return found

    try:
        await hub.async_refresh_persons()
    except (EngineConnectionError, EngineError):
        return None
    return _find()


def _resolve_call_camera(call: ServiceCall) -> tuple[HaVisionConfigEntry, str, str]:
    """Resolve the camera an action was called for."""
    camera_query = call.data.get(ATTR_CAMERA)
    resolved = resolve_camera(
        call.hass,
        camera_query=camera_query,
        entity_ids=call.data.get("entity_id"),
        device_ids=call.data.get("device_id"),
        area_ids=call.data.get("area_id"),
    )
    if resolved is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="camera_not_found",
            translation_placeholders={"camera": str(camera_query or "target")},
        )
    return resolved


@contextmanager
def _engine_errors() -> Iterator[None]:
    """Turn engine failures into errors Home Assistant can show."""
    try:
        yield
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


async def _async_handle_identify(call: ServiceCall) -> ServiceResponse:
    """Handle ha_vision.identify service call."""
    entry, camera_id, camera_name = _resolve_call_camera(call)
    with _engine_errors():
        results = await entry.runtime_data.client.identify(
            camera_id, duration_s=call.data[ATTR_DURATION_S]
        )
    return {
        "camera_id": camera_id,
        "camera_name": camera_name,
        "results": [result.to_dict() for result in results],
    }


async def _async_handle_capture_sample(call: ServiceCall) -> ServiceResponse:
    """Handle ha_vision.capture_sample service call."""
    entry, camera_id, _camera_name = _resolve_call_camera(call)
    person_query = call.data[ATTR_PERSON]
    person = await resolve_person(entry, person_query)
    if person is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="person_not_found",
            translation_placeholders={"person": person_query},
        )
    with _engine_errors():
        sample = await entry.runtime_data.client.capture_sample(
            camera_id, person.id, duration_s=call.data[ATTR_DURATION_S]
        )
    return sample.to_dict()


async def _async_handle_label_gaze(call: ServiceCall) -> None:
    """Handle ha_vision.label_gaze service call."""
    entry, camera_id, _camera_name = _resolve_call_camera(call)
    with _engine_errors():
        await entry.runtime_data.client.label_gaze(
            camera_id, call.data[ATTR_TIMESTAMP], call.data[ATTR_INTENDED]
        )


def async_register_services(hass: HomeAssistant) -> None:
    """Register HA Vision services idempotently."""
    if not hass.services.has_service(DOMAIN, SERVICE_IDENTIFY):
        hass.services.async_register(
            DOMAIN,
            SERVICE_IDENTIFY,
            _async_handle_identify,
            schema=SERVICE_IDENTIFY_SCHEMA,
            supports_response=SupportsResponse.ONLY,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_CAPTURE_SAMPLE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_CAPTURE_SAMPLE,
            _async_handle_capture_sample,
            schema=SERVICE_CAPTURE_SAMPLE_SCHEMA,
            supports_response=SupportsResponse.OPTIONAL,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_LABEL_GAZE):
        hass.services.async_register(
            DOMAIN,
            SERVICE_LABEL_GAZE,
            _async_handle_label_gaze,
            schema=SERVICE_LABEL_GAZE_SCHEMA,
        )
