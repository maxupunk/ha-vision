"""Persistence domain records for SQLite storage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

SampleSource = Literal["camera", "upload", "review", "frigate"]
FaceStatus = Literal["pending", "assigned", "discarded"]


@dataclass(frozen=True)
class PersonRecord:
    """Stored person entity."""

    id: str
    name: str
    person_entity_id: str | None
    created_at: float
    sample_count: int = 0


@dataclass(frozen=True)
class SampleRecord:
    """Stored enrolled face sample with normalized 512-D embedding."""

    id: str
    person_id: str
    source: SampleSource
    embedding: NDArray[np.float32]
    crop_path: str
    quality: dict[str, Any]
    created_at: float


@dataclass(frozen=True)
class FaceRecord:
    """Stored review-queue face detection."""

    id: str
    camera_id: str
    ts: float
    predicted_person_id: str | None
    predicted_person_name: str | None
    confidence: float
    embedding: NDArray[np.float32]
    crop_path: str
    snapshot_path: str
    quality: dict[str, Any]
    status: FaceStatus
