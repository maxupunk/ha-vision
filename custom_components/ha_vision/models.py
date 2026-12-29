"""Typed data models for the HA Vision integration."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .const import (
    CAMERA_STATUS_STARTING,
    DEFAULT_BEST_SHOT_WINDOW_S,
    DEFAULT_DEVICE,
    DEFAULT_FACE_FPS,
    DEFAULT_FPS,
    DEFAULT_HEARTBEAT_S,
    DEFAULT_HWACCEL,
    DEFAULT_MAX_MOTION,
    DEFAULT_MAX_PITCH,
    DEFAULT_MAX_REVIEW_FACES,
    DEFAULT_MAX_ROLL_DEG,
    DEFAULT_MAX_YAW,
    DEFAULT_MIN_DET_SCORE,
    DEFAULT_MIN_FACE_SIZE,
    DEFAULT_MIN_FRAMES_ON,
    DEFAULT_MIN_SHARPNESS,
    DEFAULT_MOTION_THRESHOLD,
    DEFAULT_OFF_DELAY_S,
    DEFAULT_PERSON_CONFIDENCE,
    DEFAULT_RECOGNITION_COOLDOWN_S,
    DEFAULT_RECOGNITION_THRESHOLD,
    DEFAULT_RETENTION_DAYS,
    DEFAULT_REVIEW_MARGIN,
)


@dataclass(slots=True)
class LastFace:
    """Most recent recognized or unknown face on a camera."""

    person_id: str | None
    person: str | None
    confidence: float
    known: bool
    face_id: str | None
    ts: float

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> LastFace:
        """Create a LastFace from an engine payload dict."""
        return cls(
            person_id=data.get("person_id"),
            person=data.get("person"),
            confidence=float(data.get("confidence", 0.0)),
            known=bool(data.get("known", False)),
            face_id=data.get("face_id"),
            ts=float(data.get("ts", 0.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)


@dataclass(slots=True)
class CameraState:
    """Runtime state of a camera pipeline reported by the engine."""

    camera_id: str
    occupancy: bool = False
    person_count: int = 0
    status: str = CAMERA_STATUS_STARTING
    error: str | None = None
    enabled: bool = True
    last_face: LastFace | None = None
    last_person_ts: float | None = None
    last_face_ts: float | None = None
    last_state_ts: float | None = None

    @classmethod
    def from_dict(cls, camera_id: str, data: dict[str, Any]) -> CameraState:
        """Create a CameraState from an engine snapshot camera dict."""
        raw_last_face = data.get("last_face")
        last_face = LastFace.from_dict(raw_last_face) if isinstance(raw_last_face, dict) else None
        status = str(data.get("status", CAMERA_STATUS_STARTING))
        enabled = bool(data.get("enabled", status != "disabled"))
        raw_last_person_ts = data.get("last_person_ts")
        last_person_ts = float(raw_last_person_ts) if raw_last_person_ts is not None else None
        raw_last_face_ts = data.get("last_face_ts")
        if raw_last_face_ts is not None:
            last_face_ts: float | None = float(raw_last_face_ts)
        elif last_face is not None:
            last_face_ts = last_face.ts
        else:
            last_face_ts = None
        raw_last_state_ts = data.get("last_state_ts")
        last_state_ts = float(raw_last_state_ts) if raw_last_state_ts is not None else None
        return cls(
            camera_id=camera_id,
            occupancy=bool(data.get("occupancy", False)),
            person_count=int(data.get("person_count", 0)),
            status=status,
            error=data.get("error"),
            enabled=enabled,
            last_face=last_face,
            last_person_ts=last_person_ts,
            last_face_ts=last_face_ts,
            last_state_ts=last_state_ts,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return {
            "camera_id": self.camera_id,
            "occupancy": self.occupancy,
            "person_count": self.person_count,
            "status": self.status,
            "error": self.error,
            "enabled": self.enabled,
            "last_face": self.last_face.to_dict() if self.last_face else None,
            "last_person_ts": self.last_person_ts,
            "last_face_ts": self.last_face_ts,
            "last_state_ts": self.last_state_ts,
        }


@dataclass(slots=True)
class Person:
    """A registered person in the HA Vision engine."""

    id: str
    name: str
    person_entity_id: str | None = None
    sample_count: int = 0
    created_at: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Person:
        """Create a Person from an engine API response."""
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            person_entity_id=data.get("person_entity_id"),
            sample_count=int(data.get("sample_count", 0)),
            created_at=str(data.get("created_at", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)


@dataclass(slots=True)
class FaceSample:
    """A stored training face sample belonging to a person."""

    id: str
    person_id: str
    source: str
    quality: dict[str, Any] = field(default_factory=dict)
    created_at: str = ""
    image_url: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FaceSample:
        """Create a FaceSample from an engine API response."""
        return cls(
            id=str(data["id"]),
            person_id=str(data["person_id"]),
            source=str(data.get("source", "")),
            quality=dict(data.get("quality") or {}),
            created_at=str(data.get("created_at", "")),
            image_url=str(data.get("image_url", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)


@dataclass(slots=True)
class ReviewFace:
    """A captured face awaiting review in the triage queue."""

    id: str
    camera_id: str
    ts: float
    predicted_person_id: str | None = None
    predicted_person: str | None = None
    confidence: float = 0.0
    status: str = "pending"
    quality: dict[str, Any] = field(default_factory=dict)
    image_url: str = ""
    snapshot_url: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReviewFace:
        """Create a ReviewFace from an engine API response."""
        return cls(
            id=str(data["id"]),
            camera_id=str(data["camera_id"]),
            ts=float(data.get("ts", 0.0)),
            predicted_person_id=data.get("predicted_person_id"),
            predicted_person=data.get("predicted_person"),
            confidence=float(data.get("confidence", 0.0)),
            status=str(data.get("status", "pending")),
            quality=dict(data.get("quality") or {}),
            image_url=str(data.get("image_url", "")),
            snapshot_url=str(data.get("snapshot_url", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)


@dataclass(slots=True)
class ReviewFacesPage:
    """Paginated response for review queue faces."""

    items: list[ReviewFace]
    total: int

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ReviewFacesPage:
        """Create a ReviewFacesPage from an engine API response."""
        raw_items = data.get("items") or []
        return cls(
            items=[ReviewFace.from_dict(item) for item in raw_items],
            total=int(data.get("total", len(raw_items))),
        )


@dataclass(slots=True)
class IdentifyResult:
    """Single face match returned by on-demand identification."""

    person_id: str | None
    person: str | None
    confidence: float
    known: bool
    face_id: str | None = None
    quality: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> IdentifyResult:
        """Create an IdentifyResult from an engine API response."""
        return cls(
            person_id=data.get("person_id"),
            person=data.get("person"),
            confidence=float(data.get("confidence", 0.0)),
            known=bool(data.get("known", False)),
            face_id=data.get("face_id"),
            quality=dict(data.get("quality") or {}),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to JSON-compatible dict."""
        return asdict(self)


@dataclass(slots=True)
class CameraConfig:
    """Camera pipeline configuration pushed to the engine."""

    id: str
    name: str
    detect_url: str
    record_url: str | None = None
    fps: float = DEFAULT_FPS
    face_fps: float = DEFAULT_FACE_FPS
    enabled: bool = True
    person_confidence: float = DEFAULT_PERSON_CONFIDENCE
    min_frames_on: int = DEFAULT_MIN_FRAMES_ON
    off_delay_s: float = DEFAULT_OFF_DELAY_S
    motion_threshold: float = DEFAULT_MOTION_THRESHOLD
    heartbeat_s: float = DEFAULT_HEARTBEAT_S
    attention: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CameraConfig:
        """Create a CameraConfig from a dictionary."""
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            detect_url=str(data["detect_url"]),
            record_url=data.get("record_url") or None,
            fps=float(data.get("fps", DEFAULT_FPS)),
            face_fps=float(data.get("face_fps", DEFAULT_FACE_FPS)),
            enabled=bool(data.get("enabled", True)),
            person_confidence=float(data.get("person_confidence", DEFAULT_PERSON_CONFIDENCE)),
            min_frames_on=int(data.get("min_frames_on", DEFAULT_MIN_FRAMES_ON)),
            off_delay_s=float(data.get("off_delay_s", DEFAULT_OFF_DELAY_S)),
            motion_threshold=float(data.get("motion_threshold", DEFAULT_MOTION_THRESHOLD)),
            heartbeat_s=float(data.get("heartbeat_s", DEFAULT_HEARTBEAT_S)),
            attention=bool(data.get("attention", False)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to engine API payload dict."""
        return asdict(self)


@dataclass(slots=True)
class VisionSettings:
    """Global computer-vision settings pushed to the engine."""

    recognition_threshold: float = DEFAULT_RECOGNITION_THRESHOLD
    review_margin: float = DEFAULT_REVIEW_MARGIN
    min_face_size: int = DEFAULT_MIN_FACE_SIZE
    min_sharpness: float = DEFAULT_MIN_SHARPNESS
    max_motion: float = DEFAULT_MAX_MOTION
    max_yaw: float = DEFAULT_MAX_YAW
    max_pitch: float = DEFAULT_MAX_PITCH
    max_roll_deg: float = DEFAULT_MAX_ROLL_DEG
    min_det_score: float = DEFAULT_MIN_DET_SCORE
    best_shot_window_s: float = DEFAULT_BEST_SHOT_WINDOW_S
    recognition_cooldown_s: float = DEFAULT_RECOGNITION_COOLDOWN_S
    device: str = DEFAULT_DEVICE
    hwaccel: str = DEFAULT_HWACCEL
    retention_days: int = DEFAULT_RETENTION_DAYS
    max_review_faces: int = DEFAULT_MAX_REVIEW_FACES

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VisionSettings:
        """Create VisionSettings from a mapping (applying defaults for missing keys)."""
        return cls(
            recognition_threshold=float(
                data.get("recognition_threshold", DEFAULT_RECOGNITION_THRESHOLD)
            ),
            review_margin=float(data.get("review_margin", DEFAULT_REVIEW_MARGIN)),
            min_face_size=int(data.get("min_face_size", DEFAULT_MIN_FACE_SIZE)),
            min_sharpness=float(data.get("min_sharpness", DEFAULT_MIN_SHARPNESS)),
            max_motion=float(data.get("max_motion", DEFAULT_MAX_MOTION)),
            max_yaw=float(data.get("max_yaw", DEFAULT_MAX_YAW)),
            max_pitch=float(data.get("max_pitch", DEFAULT_MAX_PITCH)),
            max_roll_deg=float(data.get("max_roll_deg", DEFAULT_MAX_ROLL_DEG)),
            min_det_score=float(data.get("min_det_score", DEFAULT_MIN_DET_SCORE)),
            best_shot_window_s=float(data.get("best_shot_window_s", DEFAULT_BEST_SHOT_WINDOW_S)),
            recognition_cooldown_s=float(
                data.get("recognition_cooldown_s", DEFAULT_RECOGNITION_COOLDOWN_S)
            ),
            device=str(data.get("device", DEFAULT_DEVICE)),
            hwaccel=str(data.get("hwaccel", DEFAULT_HWACCEL)),
            retention_days=int(data.get("retention_days", DEFAULT_RETENTION_DAYS)),
            max_review_faces=int(data.get("max_review_faces", DEFAULT_MAX_REVIEW_FACES)),
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to engine API payload dict."""
        return asdict(self)


@dataclass(slots=True)
class EngineConfig:
    """Full engine configuration (global settings + camera list)."""

    settings: VisionSettings = field(default_factory=VisionSettings)
    cameras: list[CameraConfig] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> EngineConfig:
        """Create EngineConfig from an engine API response."""
        return cls(
            settings=VisionSettings.from_dict(data.get("settings") or {}),
            cameras=[CameraConfig.from_dict(cam) for cam in (data.get("cameras") or [])],
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to engine API payload dict."""
        return {
            "settings": self.settings.to_dict(),
            "cameras": [cam.to_dict() for cam in self.cameras],
        }
