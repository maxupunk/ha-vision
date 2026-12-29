"""Shared domain contracts between the vision engine and the API/service layers."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, runtime_checkable
from urllib.parse import urlsplit, urlunsplit

import numpy as np
from numpy.typing import NDArray

CameraStatus = Literal["starting", "online", "offline", "disabled", "error"]

QualityReason = Literal[
    "invalid_image",
    "no_face",
    "multiple_faces",
    "blurry",
    "too_small",
    "not_frontal",
    "low_confidence",
    "moving",
]

_ENV_PLACEHOLDER_RE = re.compile(r"\{(HA_VISION_[A-Z0-9_]+)\}")
_URL_USERINFO_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://)([^/\s@]+)@")
_PARAM_CREDENTIAL_RE = re.compile(
    r"((?i:password|passwd|pwd|pass|token|api_key|apikey))="
    r"(?!\{HA_VISION_[A-Z0-9_]+\}(?:[&\s;?]|$))[^&\s;?]+"
)


class MissingEnvVarError(ValueError):
    """Raised when a URL references a ``{HA_VISION_*}`` env var that is unset or empty."""

    def __init__(self, env_var: str) -> None:
        self.env_var = env_var
        super().__init__(f"missing env {env_var}")


def expand_env_placeholders(
    url: str,
    *,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Expand ``{HA_VISION_[A-Z0-9_]+}`` placeholders in *url* from environment variables.

    Only variables with the ``HA_VISION_`` prefix are expanded; arbitrary placeholders
    such as ``{PATH}`` or ``{HOME}`` are left untouched. Callers must only invoke this
    when building ffmpeg/ffprobe commands and must never store, return, or log the
    expanded URL.
    """
    if "{HA_VISION_" not in url:
        return url

    env = os.environ if environ is None else environ

    def _replace(match: re.Match[str]) -> str:
        var_name = match.group(1)
        value = env.get(var_name)
        if not value:
            raise MissingEnvVarError(var_name)
        return value

    return _ENV_PLACEHOLDER_RE.sub(_replace, url)


def redact_text(text: str) -> str:
    """Redact embedded URL userinfo and query/path credential params in arbitrary text."""
    if not text:
        return text

    result = text
    if "://" in result:

        def _replace(match: re.Match[str]) -> str:
            scheme = match.group(1)
            userinfo = match.group(2)
            return f"{scheme}***:***@" if ":" in userinfo else f"{scheme}***@"

        result = _URL_USERINFO_RE.sub(_replace, result)

    return _PARAM_CREDENTIAL_RE.sub(r"\1=***", result)


def redact_url(url: str | None) -> str:
    """Return URL with embedded userinfo and query/path credentials redacted."""
    if not url:
        return ""
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<invalid-url>"
    sanitized = url
    if parts.username is not None or parts.password is not None:
        host = parts.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        port = f":{parts.port}" if parts.port is not None else ""
        netloc = f"***:***@{host}{port}"
        sanitized = urlunsplit((parts.scheme, netloc, parts.path, parts.query, parts.fragment))
    return _PARAM_CREDENTIAL_RE.sub(r"\1=***", sanitized)


@dataclass(frozen=True)
class CameraConfig:
    """Configuration for a single camera pipeline."""

    id: str
    name: str
    detect_url: str
    record_url: str | None = None
    fps: float = 3.0
    face_fps: float = 5.0
    enabled: bool = True
    person_confidence: float = 0.5
    min_frames_on: int = 2
    off_delay_s: float = 10.0
    motion_threshold: float = 0.02
    heartbeat_s: float = 5.0
    attention: bool = False


@dataclass(frozen=True)
class VisionSettings:
    """Global vision, quality gate, hardware, and retention settings."""

    recognition_threshold: float = 0.45
    review_margin: float = 0.10
    min_face_size: int = 80
    min_sharpness: float = 80.0
    max_motion: float = 0.05
    max_yaw: float = 0.35
    max_pitch: float = 0.32
    max_roll_deg: float = 20.0
    min_det_score: float = 0.78
    best_shot_window_s: float = 2.0
    recognition_cooldown_s: float = 30.0
    device: str = "AUTO"
    hwaccel: str = "none"
    retention_days: int = 3
    max_review_faces: int = 500


@dataclass(frozen=True)
class FaceQuality:
    """Quality metrics and gate outcome for a detected face candidate."""

    sharpness: float
    size: int
    yaw: float
    roll: float
    motion: float
    det_score: float
    score: float
    passed: bool
    reasons: tuple[str, ...]
    pitch: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialize quality metrics to a JSON-friendly dictionary."""
        return {
            "sharpness": round(float(self.sharpness), 3),
            "size": int(self.size),
            "yaw": round(float(self.yaw), 4),
            "pitch": round(float(self.pitch), 4),
            "roll": round(float(self.roll), 3),
            "motion": round(float(self.motion), 4),
            "det_score": round(float(self.det_score), 4),
            "score": round(float(self.score), 4),
            "passed": bool(self.passed),
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class FaceShot:
    """Captured face candidate with crop, full snapshot, embedding, and quality."""

    camera_id: str
    ts: float
    crop_jpeg: bytes
    snapshot_jpeg: bytes
    embedding: NDArray[np.float32]
    quality: FaceQuality
    bbox: tuple[int, int, int, int]


@dataclass(frozen=True)
class Match:
    """Result of matching a face embedding against the known-person index."""

    person_id: str | None
    score: float


class FaceValidationError(ValueError):
    """Raised when an image does not contain a single acceptable face for enrollment."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail


class ModelsNotLoadedError(RuntimeError):
    """Raised when vision inference is requested while ONNX models are unavailable."""


def _bbox_area(bbox: tuple[int, int, int, int]) -> int:
    x1, y1, x2, y2 = bbox
    return max(0, x2 - x1) * max(0, y2 - y1)


def select_single_face(shots: Sequence[FaceShot]) -> FaceShot:
    """Validate and return the single dominant passing face from analyzed shots.

    Raises ``FaceValidationError`` with a machine-readable ``reason`` suitable
    for HTTP 422 responses (``no_face``, ``multiple_faces``, ``too_small``,
    ``blurry``, ``not_frontal``, ``low_confidence``).
    """
    if not shots:
        raise FaceValidationError("no_face", "No face detected in the image.")

    passing = [shot for shot in shots if shot.quality.passed]
    if len(passing) > 1:
        raise FaceValidationError(
            "multiple_faces",
            f"Expected a single face, found {len(passing)} passing faces.",
        )

    if len(passing) == 1:
        chosen = passing[0]
        chosen_area = max(1, _bbox_area(chosen.bbox))
        for other in shots:
            if other is chosen:
                continue
            other_area = _bbox_area(other.bbox)
            if other.quality.det_score >= 0.5 and other_area >= 0.5 * chosen_area:
                raise FaceValidationError(
                    "multiple_faces",
                    "Multiple prominent faces detected in the image.",
                )
        return chosen

    # None passed: distinguish multiple prominent faces vs quality failure of dominant face
    ordered = sorted(shots, key=lambda s: (_bbox_area(s.bbox), s.quality.det_score), reverse=True)
    dominant = ordered[0]
    dominant_area = max(1, _bbox_area(dominant.bbox))
    prominent_others = [
        other
        for other in ordered[1:]
        if other.quality.det_score >= 0.5 and _bbox_area(other.bbox) >= 0.5 * dominant_area
    ]
    if prominent_others:
        raise FaceValidationError(
            "multiple_faces",
            "Multiple prominent faces detected in the image.",
        )

    primary_reason = dominant.quality.reasons[0] if dominant.quality.reasons else "low_confidence"
    detail_map = {
        "too_small": (
            f"Face is too small ({dominant.quality.size}px); "
            "move closer or use a higher-resolution photo."
        ),
        "blurry": (
            f"Face is too blurry (sharpness={dominant.quality.sharpness:.1f}); use a sharper photo."
        ),
        "not_frontal": (
            f"Face is not frontal enough (yaw={dominant.quality.yaw:.2f}, "
            f"pitch={dominant.quality.pitch:.2f}, "
            f"roll={dominant.quality.roll:.1f}deg)."
        ),
        "low_confidence": (
            f"Face detection confidence too low ({dominant.quality.det_score:.2f})."
        ),
        "moving": "Face shows too much motion blur.",
    }
    raise FaceValidationError(
        primary_reason,
        detail_map.get(primary_reason, f"Face failed quality gate: {primary_reason}."),
    )


@runtime_checkable
class VisionEvents(Protocol):
    """Callback interface emitted by VisionEngine from worker threads."""

    def on_state(
        self,
        camera_id: str,
        occupancy: bool,
        person_count: int,
        ts: float,
    ) -> None: ...

    def on_person_detected(
        self,
        camera_id: str,
        count: int,
        snapshot_jpeg: bytes,
        ts: float,
    ) -> None: ...

    def on_best_face(self, shot: FaceShot, match: Match) -> None: ...

    def on_attention(self, camera_id: str, match: Match, ts: float) -> None: ...

    def on_camera_status(
        self,
        camera_id: str,
        status: CameraStatus,
        error: str | None = None,
    ) -> None: ...


@runtime_checkable
class FaceMatcher(Protocol):
    """Thread-safe matcher mapping a 512-D L2-normalized embedding to a person."""

    def match(self, embedding: np.ndarray) -> Match: ...


@runtime_checkable
class VisionEngineProtocol(Protocol):
    """Public control surface implemented by ``VisionEngine``."""

    def apply_cameras(self, cameras: list[CameraConfig]) -> None: ...

    def update_settings(self, settings: VisionSettings) -> None: ...

    def set_enabled(self, camera_id: str, enabled: bool) -> None: ...

    def clear_cooldown(self, camera_id: str | None = None) -> None: ...

    def identify(
        self,
        camera_id: str,
        duration_s: float = 3.0,
    ) -> list[tuple[FaceShot, Match]]: ...

    def analyze_image(self, jpeg: bytes) -> list[FaceShot]: ...

    def get_latest_frame_jpeg(self, camera_id: str) -> bytes | None: ...

    def health(self) -> dict[str, Any]: ...

    def stop(self) -> None: ...
