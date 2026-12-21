"""Service layer for HA Vision Engine."""

from __future__ import annotations

from .errors import (
    BadRequestError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    ServiceError,
)
from .events import EngineEventBridge
from .redaction import CredentialRedactionFilter, configure_logging, redact_text
from .state import CameraRuntimeState, RuntimeStateStore
from .vision_service import FaceIndexProtocol, VisionService
from .ws_hub import WebSocketHub

__all__ = [
    "BadRequestError",
    "CameraRuntimeState",
    "ConflictError",
    "CredentialRedactionFilter",
    "EngineEventBridge",
    "FaceIndexProtocol",
    "InvalidInputError",
    "NotFoundError",
    "RuntimeStateStore",
    "ServiceError",
    "VisionService",
    "WebSocketHub",
    "configure_logging",
    "redact_text",
]
