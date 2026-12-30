"""Pydantic request and configuration schemas for the REST API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ha_vision_engine.contracts import CameraConfig, VisionSettings

_DEFAULT_SETTINGS = VisionSettings()


class VisionSettingsSchema(BaseModel):
    """Global vision, quality-gate, hardware, and retention settings."""

    recognition_threshold: float = Field(
        default=_DEFAULT_SETTINGS.recognition_threshold, ge=0.0, le=1.0
    )
    review_margin: float = Field(default=_DEFAULT_SETTINGS.review_margin, ge=0.0, le=1.0)
    min_face_size: int = Field(default=_DEFAULT_SETTINGS.min_face_size, ge=16, le=2048)
    min_sharpness: float = Field(default=_DEFAULT_SETTINGS.min_sharpness, ge=0.0)
    max_motion: float = Field(default=_DEFAULT_SETTINGS.max_motion, ge=0.0, le=1.0)
    max_yaw: float = Field(default=_DEFAULT_SETTINGS.max_yaw, ge=0.0, le=1.0)
    max_pitch: float = Field(default=_DEFAULT_SETTINGS.max_pitch, ge=0.0, le=1.0)
    max_roll_deg: float = Field(default=_DEFAULT_SETTINGS.max_roll_deg, ge=0.0, le=90.0)
    min_det_score: float = Field(default=_DEFAULT_SETTINGS.min_det_score, ge=0.0, le=1.0)
    best_shot_window_s: float = Field(
        default=_DEFAULT_SETTINGS.best_shot_window_s, gt=0.0, le=30.0
    )
    recognition_cooldown_s: float = Field(
        default=_DEFAULT_SETTINGS.recognition_cooldown_s, ge=0.0, le=3600.0
    )
    device: str = Field(default=_DEFAULT_SETTINGS.device, min_length=1)
    hwaccel: str = Field(default=_DEFAULT_SETTINGS.hwaccel, min_length=1)
    retention_days: int = Field(default=_DEFAULT_SETTINGS.retention_days, ge=0, le=365)
    max_review_faces: int = Field(
        default=_DEFAULT_SETTINGS.max_review_faces, ge=0, le=100000
    )

    def to_contract(self) -> VisionSettings:
        """Convert to immutable domain ``VisionSettings``."""
        return VisionSettings(**self.model_dump())


class FaceQualitySchema(BaseModel):
    """Quality metrics and gate outcome for a detected face."""

    sharpness: float = 0.0
    size: int = 0
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    motion: float = 0.0
    det_score: float = 0.0
    score: float = 0.0
    passed: bool = False
    reasons: list[str] = Field(default_factory=list)


class CameraConfigSchema(BaseModel):
    """Per-camera pipeline configuration."""

    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)
    detect_url: str = Field(min_length=1)
    record_url: str | None = None
    fps: float = Field(default=3.0, gt=0.0, le=30.0)
    face_fps: float = Field(default=5.0, gt=0.0, le=30.0)
    enabled: bool = True
    person_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    min_frames_on: int = Field(default=2, ge=1, le=60)
    off_delay_s: float = Field(default=10.0, ge=0.0, le=600.0)
    motion_threshold: float = Field(default=0.02, ge=0.0, le=1.0)
    heartbeat_s: float = Field(default=5.0, gt=0.0, le=300.0)
    attention: bool = False

    def to_contract(self) -> CameraConfig:
        """Convert to immutable domain ``CameraConfig``."""
        return CameraConfig(**self.model_dump())


class EngineConfigSchema(BaseModel):
    """Full engine configuration payload accepted by ``PUT /api/config``."""

    settings: VisionSettingsSchema = Field(default_factory=VisionSettingsSchema)
    cameras: list[CameraConfigSchema] = Field(default_factory=list)


class CameraPatchSchema(BaseModel):
    """Payload for ``PATCH /api/cameras/{id}``."""

    enabled: bool


class IdentifyRequestSchema(BaseModel):
    """Optional payload for ``POST /api/cameras/{id}/identify``."""

    duration_s: float = Field(default=3.0, gt=0.0, le=30.0)


class CaptureSampleRequestSchema(BaseModel):
    """Payload for ``POST /api/cameras/{id}/capture_sample``."""

    person_id: str = Field(min_length=1)
    duration_s: float = Field(default=3.0, gt=0.0, le=30.0)


class GazeLabelSchema(BaseModel):
    """Payload for ``POST /api/cameras/{id}/gaze_label``."""

    ts: float
    intended: bool


class PersonCreateSchema(BaseModel):
    """Payload for ``POST /api/persons``."""

    name: str = Field(min_length=1, max_length=128)
    person_entity_id: str | None = None


class PersonUpdateSchema(BaseModel):
    """Payload for ``PATCH /api/persons/{id}``."""

    name: str | None = Field(default=None, min_length=1, max_length=128)
    person_entity_id: str | None = None


class AssignFaceRequestSchema(BaseModel):
    """Payload for ``POST /api/faces/{id}/assign``."""

    person_id: str | None = None
    new_person_name: str | None = None
