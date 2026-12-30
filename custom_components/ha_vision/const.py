"""Constants for the HA Vision integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "ha_vision"
VERSION = "0.6.0"

DEFAULT_PORT = 8765
CONF_API_KEY = "api_key"

# Subentry types
SUBENTRY_TYPE_CAMERA = "camera"

# Camera configuration keys
CONF_CAMERA_ID = "camera_id"
CONF_SOURCE_TYPE = "source_type"
SOURCE_TYPE_RTSP = "rtsp"
SOURCE_TYPE_HA_CAMERA = "ha_camera"
CONF_CAMERA_ENTITY_ID = "camera_entity_id"
CONF_DETECT_URL = "detect_url"
CONF_RECORD_URL = "record_url"
CONF_FPS = "fps"
CONF_FACE_FPS = "face_fps"
CONF_ENABLED = "enabled"
CONF_PERSON_CONFIDENCE = "person_confidence"
CONF_MIN_FRAMES_ON = "min_frames_on"
CONF_OFF_DELAY_S = "off_delay_s"
CONF_MOTION_THRESHOLD = "motion_threshold"
CONF_HEARTBEAT_S = "heartbeat_s"
CONF_ATTENTION = "attention"

# Global VisionSettings keys
CONF_RECOGNITION_THRESHOLD = "recognition_threshold"
CONF_REVIEW_MARGIN = "review_margin"
CONF_MIN_FACE_SIZE = "min_face_size"
CONF_MIN_SHARPNESS = "min_sharpness"
CONF_MAX_MOTION = "max_motion"
CONF_MAX_YAW = "max_yaw"
CONF_MAX_PITCH = "max_pitch"
CONF_MAX_ROLL_DEG = "max_roll_deg"
CONF_MIN_DET_SCORE = "min_det_score"
CONF_BEST_SHOT_WINDOW_S = "best_shot_window_s"
CONF_RECOGNITION_COOLDOWN_S = "recognition_cooldown_s"
CONF_DEVICE = "device"
CONF_HWACCEL = "hwaccel"
CONF_RETENTION_DAYS = "retention_days"
CONF_MAX_REVIEW_FACES = "max_review_faces"

# Default camera settings
DEFAULT_FPS = 3.0
DEFAULT_FACE_FPS = 5.0
DEFAULT_PERSON_CONFIDENCE = 0.5
DEFAULT_MIN_FRAMES_ON = 2
DEFAULT_OFF_DELAY_S = 10.0
DEFAULT_MOTION_THRESHOLD = 0.02
DEFAULT_HEARTBEAT_S = 5.0

# Default global VisionSettings
DEFAULT_RECOGNITION_THRESHOLD = 0.45
DEFAULT_REVIEW_MARGIN = 0.10
DEFAULT_MIN_FACE_SIZE = 80
DEFAULT_MIN_SHARPNESS = 80.0
DEFAULT_MAX_MOTION = 0.05
DEFAULT_MAX_YAW = 0.35
DEFAULT_MAX_PITCH = 0.32
DEFAULT_MAX_ROLL_DEG = 20.0
DEFAULT_MIN_DET_SCORE = 0.78
DEFAULT_BEST_SHOT_WINDOW_S = 2.0
DEFAULT_RECOGNITION_COOLDOWN_S = 30.0
DEFAULT_DEVICE = "AUTO"
DEFAULT_HWACCEL = "none"
DEFAULT_RETENTION_DAYS = 3
DEFAULT_MAX_REVIEW_FACES = 500

VALID_DEVICES = ("AUTO", "GPU", "CPU")
VALID_HWACCELS = ("none", "vaapi")

# Home Assistant bus events
EVENT_PERSON_DETECTED = "ha_vision_person_detected"
EVENT_FACE_RECOGNIZED = "ha_vision_face_recognized"
EVENT_ATTENTION = "ha_vision_attention"

# Dispatcher signal format strings
SIGNAL_CAMERA_STATE = "ha_vision_camera_state_{entry_id}"
SIGNAL_PERSONS_CHANGED = "ha_vision_persons_changed_{entry_id}"
SIGNAL_FACES_CHANGED = "ha_vision_faces_changed_{entry_id}"
SIGNAL_CONNECTION_CHANGED = "ha_vision_connection_{entry_id}"

# Camera statuses reported by engine
CAMERA_STATUS_STARTING = "starting"
CAMERA_STATUS_ONLINE = "online"
CAMERA_STATUS_OFFLINE = "offline"
CAMERA_STATUS_DISABLED = "disabled"
CAMERA_STATUS_ERROR = "error"
CAMERA_UNAVAILABLE_STATUSES = frozenset({CAMERA_STATUS_OFFLINE, CAMERA_STATUS_ERROR})

# Services & Assist intent
SERVICE_IDENTIFY = "identify"
SERVICE_CAPTURE_SAMPLE = "capture_sample"
SERVICE_LABEL_GAZE = "label_gaze"
INTENT_WHO_IS_THERE = "HaVisionWhoIsThere"

# Platforms
PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.IMAGE,
    Platform.SWITCH,
    Platform.BUTTON,
]


def signal_camera_state(entry_id: str) -> str:
    """Return dispatcher signal name for camera state updates."""
    return SIGNAL_CAMERA_STATE.format(entry_id=entry_id)


def signal_persons_changed(entry_id: str) -> str:
    """Return dispatcher signal name for person registry changes."""
    return SIGNAL_PERSONS_CHANGED.format(entry_id=entry_id)


def signal_faces_changed(entry_id: str) -> str:
    """Return dispatcher signal name for review queue changes."""
    return SIGNAL_FACES_CHANGED.format(entry_id=entry_id)


def signal_connection_changed(entry_id: str) -> str:
    """Return dispatcher signal name for engine WS connection changes."""
    return SIGNAL_CONNECTION_CHANGED.format(entry_id=entry_id)
