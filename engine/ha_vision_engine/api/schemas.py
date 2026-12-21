"""Pydantic request and configuration schemas for the REST API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ha_vision_engine.contracts import CameraConfig, VisionSettings


class VisionSettingsSchema(BaseModel):
    """Global vision, quality-gate, hardware, and retention settings."""

    recognition_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    review_margin: float = Field(default=0.10, ge=0.0, le=1.0)
    min_face_size: int = Field(default=80, ge=16, le=2048)
    min_sharpness: float = Field(default=60.0, ge=0.0)
    max_motion: float = Field(default=0.08, ge=0.0, le=1.0)
    max_yaw: float = Field(default=0.35, ge=0.0, le=1.0)
    max_roll_deg: float = Field(default=20.0, ge=0.0, le=90.0)
    min_det_score: float = Field(default=0.6, ge=0.0, le=1.0)
    best_shot_window_s: float = Field(default=2.0, gt=0.0, le=30.0)
    recognition_cooldown_s: float = Field(default=30.0, ge=0.0, le=3600.0)
    device: str = Field(default="AUTO", min_length=1)
    hwaccel: str = Field(default="none", min_length=1)
    retention_days: int = Field(default=3, ge=0, le=365)
    max_review_faces: int = Field(default=500, ge=0, le=100000)

    def to_contract(self) -> VisionSettings:
        """Convert to immutable domain ``VisionSettings``."""
        return VisionSettings(**self.model_dump())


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
