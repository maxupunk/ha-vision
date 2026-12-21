"""Shared face-observation recorder consolidating review-queue persistence and last_face state."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from ha_vision_engine.contracts import FaceShot, Match, VisionSettings
from ha_vision_engine.store import FaceRepository, MediaStore, PersonRepository

from .state import RuntimeStateStore


@dataclass(frozen=True)
class RecordedFaceObservation:
    """Resolved outcome of evaluating a face shot against enrolled persons & review rules."""

    camera_id: str
    person_id: str | None
    person: str | None
    confidence: float
    known: bool
    face_id: str | None
    ts: float
    crop_jpeg: bytes
    quality: dict[str, Any]

    def to_last_face_dict(self) -> dict[str, Any]:
        """Serialize as ``RuntimeStateStore.last_face`` metadata."""
        return {
            "person_id": self.person_id,
            "person": self.person,
            "confidence": self.confidence,
            "known": self.known,
            "face_id": self.face_id,
            "ts": self.ts,
        }

    def to_identify_result_dict(self) -> dict[str, Any]:
        """Serialize as an item in ``POST /api/cameras/{id}/identify`` response."""
        return {
            "person_id": self.person_id,
            "person": self.person,
            "confidence": self.confidence,
            "known": self.known,
            "face_id": self.face_id,
            "quality": self.quality,
        }

    def to_ws_event(self) -> dict[str, Any]:
        """Serialize as a WebSocket ``face_recognized`` event."""
        return {
            "type": "face_recognized",
            "camera": self.camera_id,
            **self.to_last_face_dict(),
        }


class FaceObservationRecorder:
    """Evaluates review rules, persists review faces, and updates runtime ``last_face`` state.

    Shared by ``EngineEventBridge.on_best_face`` and ``VisionService.identify_camera``
    so continuous detection and on-demand identification never diverge.
    """

    def __init__(
        self,
        *,
        persons: PersonRepository,
        faces: FaceRepository,
        media: MediaStore,
        state_store: RuntimeStateStore,
    ) -> None:
        self._persons = persons
        self._faces = faces
        self._media = media
        self._state = state_store

    def record(
        self,
        shot: FaceShot,
        match: Match,
        settings: VisionSettings,
    ) -> RecordedFaceObservation:
        """Resolve person match, persist review face if needed, and return observation."""
        known = match.person_id is not None
        person_name: str | None = None
        if match.person_id is not None:
            person = self._persons.get_person(match.person_id)
            if person is not None:
                person_name = person.name
            else:
                known = False

        score = float(match.score)
        predicted_person_id = match.person_id if known else None
        needs_review = (not known) or (
            score < settings.recognition_threshold + settings.review_margin
        )
        face_id: str | None = None
        if needs_review:
            face_id = self._persist_review_face(
                shot=shot,
                predicted_person_id=predicted_person_id,
                confidence=score,
            )

        return RecordedFaceObservation(
            camera_id=shot.camera_id,
            person_id=predicted_person_id,
            person=person_name,
            confidence=round(score, 4),
            known=known,
            face_id=face_id,
            ts=float(shot.ts),
            crop_jpeg=shot.crop_jpeg,
            quality=shot.quality.to_dict(),
        )

    def update_runtime_last_face(self, obs: RecordedFaceObservation) -> None:
        """Update ``RuntimeStateStore`` with the observation's crop and ``last_face`` metadata."""
        self._state.set_latest_face(
            obs.camera_id,
            crop_jpeg=obs.crop_jpeg,
            last_face=obs.to_last_face_dict(),
            ts=obs.ts,
        )

    def _persist_review_face(
        self,
        *,
        shot: FaceShot,
        predicted_person_id: str | None,
        confidence: float,
    ) -> str:
        face_id = uuid.uuid4().hex
        crop_path = self._media.save_jpeg("face", face_id, shot.crop_jpeg)
        snapshot_path = self._media.save_jpeg("snapshot", face_id, shot.snapshot_jpeg)
        self._faces.create_face(
            face_id=face_id,
            camera_id=shot.camera_id,
            ts=float(shot.ts),
            predicted_person_id=predicted_person_id,
            confidence=confidence,
            embedding=shot.embedding,
            crop_path=crop_path,
            snapshot_path=snapshot_path,
            quality=shot.quality.to_dict(),
            status="pending",
        )
        return face_id
