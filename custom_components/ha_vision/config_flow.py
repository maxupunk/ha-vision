"""Config flow, options flow, and camera subentry flow for HA Vision."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentry,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import slugify
import voluptuous as vol

from .api import EngineClient, EngineConnectionError, EngineError
from .const import (
    CONF_API_KEY,
    CONF_ATTENTION,
    CONF_BEST_SHOT_WINDOW_S,
    CONF_CAMERA_ENTITY_ID,
    CONF_CAMERA_ID,
    CONF_DETECT_URL,
    CONF_DEVICE,
    CONF_ENABLED,
    CONF_FACE_FPS,
    CONF_FPS,
    CONF_HEARTBEAT_S,
    CONF_HWACCEL,
    CONF_MAX_MOTION,
    CONF_MAX_PITCH,
    CONF_MAX_REVIEW_FACES,
    CONF_MAX_ROLL_DEG,
    CONF_MAX_YAW,
    CONF_MIN_DET_SCORE,
    CONF_MIN_FACE_SIZE,
    CONF_MIN_FRAMES_ON,
    CONF_MIN_SHARPNESS,
    CONF_MOTION_THRESHOLD,
    CONF_OFF_DELAY_S,
    CONF_PERSON_CONFIDENCE,
    CONF_RECOGNITION_COOLDOWN_S,
    CONF_RECOGNITION_THRESHOLD,
    CONF_RECORD_URL,
    CONF_RETENTION_DAYS,
    CONF_REVIEW_MARGIN,
    CONF_SOURCE_TYPE,
    DEFAULT_FACE_FPS,
    DEFAULT_FPS,
    DEFAULT_HEARTBEAT_S,
    DEFAULT_MIN_FRAMES_ON,
    DEFAULT_MOTION_THRESHOLD,
    DEFAULT_OFF_DELAY_S,
    DEFAULT_PERSON_CONFIDENCE,
    DEFAULT_PORT,
    DOMAIN,
    SOURCE_TYPE_HA_CAMERA,
    SOURCE_TYPE_RTSP,
    SUBENTRY_TYPE_CAMERA,
    VALID_DEVICES,
    VALID_HWACCELS,
)
from .hub import camera_id_from_subentry
from .models import VisionSettings

_LOGGER = logging.getLogger(__name__)

_ALLOWED_STREAM_SCHEMES = ("rtsp://", "rtsps://", "http://", "https://", "rtmp://")


def _is_valid_stream_url(url: str) -> bool:
    """Return True if url starts with a supported stream protocol."""
    lowered = url.strip().lower()
    return any(lowered.startswith(scheme) for scheme in _ALLOWED_STREAM_SCHEMES)


def is_duplicate_camera_id(
    entry: ConfigEntry,
    camera_id: str,
    *,
    exclude_subentry_id: str | None = None,
) -> bool:
    """Return True if another camera subentry on *entry* already uses *camera_id*."""
    for subentry in entry.subentries.values():
        if subentry.subentry_type != SUBENTRY_TYPE_CAMERA:
            continue
        if exclude_subentry_id is not None and subentry.subentry_id == exclude_subentry_id:
            continue
        if camera_id_from_subentry(subentry) == camera_id:
            return True
    return False


def build_camera_subentry_data(
    entry: ConfigEntry,
    *,
    name: str,
    source_type: str,
    user_input: dict[str, Any],
    reconfigure_subentry: ConfigSubentry | None = None,
) -> tuple[str, dict[str, Any], dict[str, str]]:
    """Validate and build normalized camera subentry data.

    Returns ``(camera_id, data, errors)`` where ``errors`` maps field names (or ``"base"``)
    to validation error codes.
    """
    errors: dict[str, str] = {}
    clean_name = name.strip()
    if reconfigure_subentry is not None:
        camera_id = camera_id_from_subentry(reconfigure_subentry)
        enabled = bool(reconfigure_subentry.data.get(CONF_ENABLED, True))
        attention = bool(reconfigure_subentry.data.get(CONF_ATTENTION, False))
        exclude_subentry_id: str | None = reconfigure_subentry.subentry_id
    else:
        camera_id = slugify(clean_name)
        enabled = True
        attention = False
        exclude_subentry_id = None

    extra: dict[str, Any] = {}
    if source_type == SOURCE_TYPE_RTSP:
        detect_url = str(user_input.get(CONF_DETECT_URL) or "").strip()
        record_url = str(user_input.get(CONF_RECORD_URL) or "").strip()
        if not _is_valid_stream_url(detect_url):
            errors[CONF_DETECT_URL] = "invalid_url"
        elif record_url and not _is_valid_stream_url(record_url):
            errors[CONF_RECORD_URL] = "invalid_url"
        else:
            extra = {
                CONF_DETECT_URL: detect_url,
                CONF_RECORD_URL: record_url or None,
            }
    elif source_type == SOURCE_TYPE_HA_CAMERA:
        camera_entity_id = str(user_input.get(CONF_CAMERA_ENTITY_ID) or "").strip()
        if (
            not camera_entity_id
            or not camera_entity_id.startswith("camera.")
            or len(camera_entity_id) <= len("camera.")
        ):
            errors[CONF_CAMERA_ENTITY_ID] = "missing_camera_entity"
        else:
            extra = {CONF_CAMERA_ENTITY_ID: camera_entity_id}
    else:
        errors[CONF_SOURCE_TYPE] = "invalid_source_type"

    if not errors and (
        not camera_id
        or is_duplicate_camera_id(entry, camera_id, exclude_subentry_id=exclude_subentry_id)
    ):
        errors["base"] = "duplicate_camera"

    if errors:
        return camera_id, {}, errors

    data: dict[str, Any] = {
        CONF_CAMERA_ID: camera_id,
        CONF_NAME: clean_name,
        CONF_SOURCE_TYPE: source_type,
        CONF_ENABLED: enabled,
        CONF_ATTENTION: attention,
        CONF_FPS: float(user_input.get(CONF_FPS, DEFAULT_FPS)),
        CONF_FACE_FPS: float(user_input.get(CONF_FACE_FPS, DEFAULT_FACE_FPS)),
        CONF_PERSON_CONFIDENCE: float(
            user_input.get(CONF_PERSON_CONFIDENCE, DEFAULT_PERSON_CONFIDENCE)
        ),
        CONF_MIN_FRAMES_ON: int(user_input.get(CONF_MIN_FRAMES_ON, DEFAULT_MIN_FRAMES_ON)),
        CONF_OFF_DELAY_S: float(user_input.get(CONF_OFF_DELAY_S, DEFAULT_OFF_DELAY_S)),
        CONF_MOTION_THRESHOLD: float(
            user_input.get(CONF_MOTION_THRESHOLD, DEFAULT_MOTION_THRESHOLD)
        ),
        CONF_HEARTBEAT_S: float(user_input.get(CONF_HEARTBEAT_S, DEFAULT_HEARTBEAT_S)),
        **extra,
    }
    return camera_id, data, {}


async def _async_validate_engine_connection(
    hass: HomeAssistant,
    host: str,
    port: int,
    api_key: str | None,
) -> dict[str, str]:
    """Validate engine reachability and API key authentication."""
    client = EngineClient(
        async_get_clientsession(hass),
        host=host,
        port=port,
        api_key=api_key,
    )
    try:
        await client.health()
        await client.get_config()
    except EngineError as err:
        if err.status in (401, 403):
            return {"base": "invalid_auth"}
        _LOGGER.warning("Engine validation returned HTTP %s: %s", err.status, err.message)
        return {"base": "cannot_connect"}
    except EngineConnectionError:
        return {"base": "cannot_connect"}
    except Exception:  # noqa: BLE001
        _LOGGER.exception("Unexpected error validating HA Vision engine connection")
        return {"base": "unknown"}
    return {}


def _build_connection_schema(defaults: dict[str, Any] | None = None) -> vol.Schema:
    """Build user/reconfigure connection schema."""
    data = defaults or {}
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=data.get(CONF_HOST, "")): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
            vol.Required(CONF_PORT, default=int(data.get(CONF_PORT, DEFAULT_PORT))): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
            vol.Optional(CONF_API_KEY, default=data.get(CONF_API_KEY, "")): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


def _camera_tuning_fields(defaults: dict[str, Any]) -> dict[Any, Any]:
    """Return common per-camera tuning schema fields."""
    return {
        vol.Optional(CONF_FPS, default=float(defaults.get(CONF_FPS, DEFAULT_FPS))): NumberSelector(
            NumberSelectorConfig(min=0.5, max=15.0, step=0.5, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Optional(
            CONF_FACE_FPS, default=float(defaults.get(CONF_FACE_FPS, DEFAULT_FACE_FPS))
        ): NumberSelector(
            NumberSelectorConfig(min=1.0, max=15.0, step=0.5, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Optional(
            CONF_PERSON_CONFIDENCE,
            default=float(defaults.get(CONF_PERSON_CONFIDENCE, DEFAULT_PERSON_CONFIDENCE)),
        ): NumberSelector(
            NumberSelectorConfig(min=0.1, max=0.95, step=0.05, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Optional(
            CONF_MIN_FRAMES_ON,
            default=int(defaults.get(CONF_MIN_FRAMES_ON, DEFAULT_MIN_FRAMES_ON)),
        ): NumberSelector(
            NumberSelectorConfig(min=1, max=10, step=1, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Optional(
            CONF_OFF_DELAY_S,
            default=float(defaults.get(CONF_OFF_DELAY_S, DEFAULT_OFF_DELAY_S)),
        ): NumberSelector(
            NumberSelectorConfig(
                min=1.0,
                max=120.0,
                step=1.0,
                unit_of_measurement="s",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
        vol.Optional(
            CONF_MOTION_THRESHOLD,
            default=float(defaults.get(CONF_MOTION_THRESHOLD, DEFAULT_MOTION_THRESHOLD)),
        ): NumberSelector(
            NumberSelectorConfig(min=0.005, max=0.2, step=0.005, mode=NumberSelectorMode.SLIDER)
        ),
        vol.Optional(
            CONF_HEARTBEAT_S,
            default=float(defaults.get(CONF_HEARTBEAT_S, DEFAULT_HEARTBEAT_S)),
        ): NumberSelector(
            NumberSelectorConfig(
                min=1.0,
                max=60.0,
                step=1.0,
                unit_of_measurement="s",
                mode=NumberSelectorMode.SLIDER,
            )
        ),
    }


class HaVisionConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle config flow for the HA Vision hub."""

    VERSION = 1
    MINOR_VERSION = 1

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle initial setup of the HA Vision engine connection."""
        errors: dict[str, str] = {}

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input[CONF_PORT])
            api_key = str(user_input.get(CONF_API_KEY) or "").strip()

            errors = await _async_validate_engine_connection(self.hass, host, port, api_key)
            if not errors:
                unique_id = f"{host.lower()}:{port}"
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"HA Vision ({host}:{port})",
                    data={
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_API_KEY: api_key,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_connection_schema(user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle reconfiguration of engine host, port, and API key."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}

        if user_input is not None:
            host = str(user_input[CONF_HOST]).strip()
            port = int(user_input[CONF_PORT])
            raw_api_key = str(user_input.get(CONF_API_KEY) or "").strip()
            api_key = raw_api_key if raw_api_key else str(entry.data.get(CONF_API_KEY) or "")

            errors = await _async_validate_engine_connection(self.hass, host, port, api_key)
            if not errors:
                new_unique_id = f"{host.lower()}:{port}"
                for existing in self._async_current_entries():
                    if existing.entry_id != entry.entry_id and existing.unique_id == new_unique_id:
                        return self.async_abort(reason="already_configured")

                self.hass.config_entries.async_update_entry(
                    entry,
                    unique_id=new_unique_id,
                    title=f"HA Vision ({host}:{port})",
                    data={
                        **entry.data,
                        CONF_HOST: host,
                        CONF_PORT: port,
                        CONF_API_KEY: api_key,
                    },
                )
                return self.async_abort(reason="reconfigure_successful")

        defaults = {
            CONF_HOST: (
                user_input.get(CONF_HOST, entry.data.get(CONF_HOST, ""))
                if user_input is not None
                else entry.data.get(CONF_HOST, "")
            ),
            CONF_PORT: (
                user_input.get(CONF_PORT, entry.data.get(CONF_PORT, DEFAULT_PORT))
                if user_input is not None
                else entry.data.get(CONF_PORT, DEFAULT_PORT)
            ),
            CONF_API_KEY: "",
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_connection_schema(defaults),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> HaVisionOptionsFlow:
        """Return options flow handler for global VisionSettings."""
        return HaVisionOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls,
        config_entry: ConfigEntry,
    ) -> dict[str, type[ConfigSubentryFlow]]:
        """Return supported subentry types (cameras)."""
        return {SUBENTRY_TYPE_CAMERA: CameraSubentryFlowHandler}


class HaVisionOptionsFlow(OptionsFlow):
    """Handle options flow for global HA Vision VisionSettings."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Edit global recognition, quality, hardware, and retention settings."""
        if user_input is not None:
            cleaned = VisionSettings.from_dict(user_input).to_dict()
            return self.async_create_entry(data=cleaned)

        current = VisionSettings.from_dict(dict(self.config_entry.options))
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_RECOGNITION_THRESHOLD, default=current.recognition_threshold
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.2, max=0.9, step=0.01, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_REVIEW_MARGIN, default=current.review_margin): NumberSelector(
                    NumberSelectorConfig(
                        min=0.0, max=0.4, step=0.01, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_MIN_FACE_SIZE, default=current.min_face_size): NumberSelector(
                    NumberSelectorConfig(
                        min=32,
                        max=256,
                        step=8,
                        unit_of_measurement="px",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(CONF_MIN_SHARPNESS, default=current.min_sharpness): NumberSelector(
                    NumberSelectorConfig(
                        min=10.0, max=300.0, step=5.0, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_MAX_MOTION, default=current.max_motion): NumberSelector(
                    NumberSelectorConfig(
                        min=0.01, max=0.5, step=0.01, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_MAX_YAW, default=current.max_yaw): NumberSelector(
                    NumberSelectorConfig(
                        min=0.1, max=0.8, step=0.05, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_MAX_PITCH, default=current.max_pitch): NumberSelector(
                    NumberSelectorConfig(
                        min=0.05, max=0.50, step=0.02, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(CONF_MAX_ROLL_DEG, default=current.max_roll_deg): NumberSelector(
                    NumberSelectorConfig(
                        min=5.0,
                        max=45.0,
                        step=1.0,
                        unit_of_measurement="°",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(CONF_MIN_DET_SCORE, default=current.min_det_score): NumberSelector(
                    NumberSelectorConfig(
                        min=0.2, max=0.95, step=0.01, mode=NumberSelectorMode.SLIDER
                    )
                ),
                vol.Required(
                    CONF_BEST_SHOT_WINDOW_S, default=current.best_shot_window_s
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=0.5,
                        max=10.0,
                        step=0.5,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_RECOGNITION_COOLDOWN_S, default=current.recognition_cooldown_s
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=5.0,
                        max=300.0,
                        step=5.0,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(CONF_DEVICE, default=current.device): SelectSelector(
                    SelectSelectorConfig(
                        options=list(VALID_DEVICES),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="device",
                    )
                ),
                vol.Required(CONF_HWACCEL, default=current.hwaccel): SelectSelector(
                    SelectSelectorConfig(
                        options=list(VALID_HWACCELS),
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="hwaccel",
                    )
                ),
                vol.Required(CONF_RETENTION_DAYS, default=current.retention_days): NumberSelector(
                    NumberSelectorConfig(
                        min=1,
                        max=90,
                        step=1,
                        unit_of_measurement="d",
                        mode=NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Required(
                    CONF_MAX_REVIEW_FACES, default=current.max_review_faces
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=50, max=5000, step=50, mode=NumberSelectorMode.SLIDER
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)


class CameraSubentryFlowHandler(ConfigSubentryFlow):
    """Handle adding and reconfiguring individual camera subentries."""

    def __init__(self) -> None:
        super().__init__()
        self._camera_name: str = ""
        self._source_type: str = SOURCE_TYPE_RTSP
        self._reconfigure_subentry: ConfigSubentry | None = None

    def _is_duplicate_camera_id(self, camera_id: str) -> bool:
        """Check whether another camera subentry already uses this camera_id."""
        current_subentry_id = (
            self._reconfigure_subentry.subentry_id if self._reconfigure_subentry else None
        )
        return is_duplicate_camera_id(
            self._get_entry(),
            camera_id,
            exclude_subentry_id=current_subentry_id,
        )

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> SubentryFlowResult:
        """Choose camera name and source type (RTSP vs Home Assistant camera)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            name = str(user_input[CONF_NAME]).strip()
            source_type = str(user_input[CONF_SOURCE_TYPE])
            camera_id = slugify(name)
            if not camera_id or self._is_duplicate_camera_id(camera_id):
                errors["base"] = "duplicate_camera"
            else:
                self._camera_name = name
                self._source_type = source_type
                if source_type == SOURCE_TYPE_HA_CAMERA:
                    return await self.async_step_ha_camera()
                return await self.async_step_rtsp()

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=self._camera_name): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(CONF_SOURCE_TYPE, default=self._source_type): SelectSelector(
                    SelectSelectorConfig(
                        options=[SOURCE_TYPE_RTSP, SOURCE_TYPE_HA_CAMERA],
                        mode=SelectSelectorMode.DROPDOWN,
                        translation_key="source_type",
                    )
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> SubentryFlowResult:
        """Start reconfiguration flow for an existing camera subentry."""
        subentry = self._get_reconfigure_subentry()
        self._reconfigure_subentry = subentry
        self._camera_name = str(subentry.data.get(CONF_NAME) or subentry.title)
        self._source_type = str(subentry.data.get(CONF_SOURCE_TYPE, SOURCE_TYPE_RTSP))
        if self._source_type == SOURCE_TYPE_HA_CAMERA:
            return await self.async_step_ha_camera()
        return await self.async_step_rtsp()

    async def async_step_rtsp(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> SubentryFlowResult:
        """Configure RTSP URLs and detection tuning for a camera."""
        errors: dict[str, str] = {}
        existing = dict(self._reconfigure_subentry.data) if self._reconfigure_subentry else {}
        defaults: dict[str, Any] = {
            CONF_NAME: self._camera_name or existing.get(CONF_NAME, ""),
            **existing,
            **(user_input or {}),
        }

        if user_input is not None:
            name = str(user_input.get(CONF_NAME) or self._camera_name).strip()
            camera_id, data, errors = build_camera_subentry_data(
                self._get_entry(),
                name=name,
                source_type=SOURCE_TYPE_RTSP,
                user_input=user_input,
                reconfigure_subentry=self._reconfigure_subentry,
            )
            if not errors:
                if self._reconfigure_subentry is not None:
                    return self.async_update_and_abort(
                        self._get_entry(),
                        self._reconfigure_subentry,
                        title=name,
                        data=data,
                    )
                return self.async_create_entry(
                    title=name,
                    data=data,
                    unique_id=camera_id,
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
                vol.Required(
                    CONF_DETECT_URL, default=defaults.get(CONF_DETECT_URL, "")
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                vol.Optional(
                    CONF_RECORD_URL, default=defaults.get(CONF_RECORD_URL) or ""
                ): TextSelector(TextSelectorConfig(type=TextSelectorType.TEXT)),
                **_camera_tuning_fields(defaults),
            }
        )
        return self.async_show_form(step_id="rtsp", data_schema=schema, errors=errors)

    async def async_step_ha_camera(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> SubentryFlowResult:
        """Configure a camera backed by an existing HA camera.* entity."""
        errors: dict[str, str] = {}
        existing = dict(self._reconfigure_subentry.data) if self._reconfigure_subentry else {}
        defaults: dict[str, Any] = {
            CONF_NAME: self._camera_name or existing.get(CONF_NAME, ""),
            **existing,
            **(user_input or {}),
        }

        if user_input is not None:
            name = str(user_input.get(CONF_NAME) or self._camera_name).strip()
            camera_id, data, errors = build_camera_subentry_data(
                self._get_entry(),
                name=name,
                source_type=SOURCE_TYPE_HA_CAMERA,
                user_input=user_input,
                reconfigure_subentry=self._reconfigure_subentry,
            )
            if not errors:
                if self._reconfigure_subentry is not None:
                    return self.async_update_and_abort(
                        self._get_entry(),
                        self._reconfigure_subentry,
                        title=name,
                        data=data,
                    )
                return self.async_create_entry(
                    title=name,
                    data=data,
                    unique_id=camera_id,
                )

        schema_dict: dict[Any, Any] = {
            vol.Required(CONF_NAME, default=defaults.get(CONF_NAME, "")): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
        }
        if defaults.get(CONF_CAMERA_ENTITY_ID):
            schema_dict[
                vol.Required(CONF_CAMERA_ENTITY_ID, default=defaults[CONF_CAMERA_ENTITY_ID])
            ] = EntitySelector(EntitySelectorConfig(domain="camera"))
        else:
            schema_dict[vol.Required(CONF_CAMERA_ENTITY_ID)] = EntitySelector(
                EntitySelectorConfig(domain="camera")
            )
        schema_dict.update(_camera_tuning_fields(defaults))

        return self.async_show_form(
            step_id="ha_camera",
            data_schema=vol.Schema(schema_dict),
            errors=errors,
        )
