"""Bridge converting VisionEngine worker callbacks into storage & WS events."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable

from ha_vision_engine.contracts import CameraStatus, FaceShot, Match, VisionSettings
from ha_vision_engine.store import FaceRepository, MediaStore, PersonRepository

from .redaction import redact_text
from .state import RuntimeStateStore
from .ws_hub import WebSocketHub

logger = logging.getLogger(__name__)


class EngineEventBridge:
    """Implements ``VisionEvents`` protocol for ``VisionEngine`` callbacks."""

    def __init__(
        self,
        *,
        state_store: RuntimeStateStore,
        ws_hub: WebSocketHub,
        persons: PersonRepository,
        faces: FaceRepository,
        media: MediaStore,
        get_settings: Callable[[], VisionSettings],
    ) -> None:
        self._state = state_store
        self._ws = ws_hub
        self._persons = persons
        self._faces = faces
        self._media = media
        self._get_settings = get_settings

    def on_state(
        self,
        camera_id: str,
        occupancy: bool,
        person_count: int,
        ts: float,
    ) -> None:
        """Handle occupancy/count update from a camera worker thread."""
        self._state.update_state(camera_id, occupancy, person_count)
        last_person_ts, last_face_ts = self._state.get_capture_timestamps(camera_id)
        self._ws.publish_from_thread(
            {
                "type": "state",
                "camera": camera_id,
                "occupancy": bool(occupancy),
                "person_count": int(person_count),
                "ts": float(ts),
                "last_person_ts": last_person_ts,
                "last_face_ts": last_face_ts,
            }
        )

    def on_person_detected(
        self,
        camera_id: str,
        count: int,
        snapshot_jpeg: bytes,
        ts: float,
    ) -> None:
        """Handle person detection snapshot from a camera worker thread."""
        self._state.set_latest_person_jpeg(camera_id, snapshot_jpeg, ts=float(ts))
        self._ws.publish_from_thread(
            {
                "type": "person_detected",
                "camera": camera_id,
                "count": int(count),
                "ts": float(ts),
            }
        )

    def on_best_face(self, shot: FaceShot, match: Match) -> None:
        """Handle a passing best-shot face, persisting to review queue when needed."""
        settings = self._get_settings()
        known = match.person_id is not None
        person_name: str | None = None
        if match.person_id is not None:
            person = self._persons.get_person(match.person_id)
            if person is not None:
                person_name = person.name
            else:
                known = False

        face_id: str | None = None
        needs_review = (not known) or (
            float(match.score) < settings.recognition_threshold + settings.review_margin
        )
        if needs_review:
            face_id = self._save_review_face(
                shot=shot,
                predicted_person_id=match.person_id if known else None,
                confidence=float(match.score),
            )

        last_face = {
            "person_id": match.person_id if known else None,
            "person": person_name,
            "confidence": round(float(match.score), 4),
            "known": known,
            "face_id": face_id,
            "ts": float(shot.ts),
        }
        self._state.set_latest_face(
            shot.camera_id,
            crop_jpeg=shot.crop_jpeg,
            last_face=last_face,
            ts=float(shot.ts),
        )

        self._ws.publish_from_thread(
            {
                "type": "face_recognized",
                "camera": shot.camera_id,
                **last_face,
            }
        )
        if face_id is not None:
            self._ws.publish_from_thread({"type": "faces_changed"})

    def on_camera_status(
        self,
        camera_id: str,
        status: CameraStatus,
        error: str | None = None,
    ) -> None:
        """Handle camera pipeline health/status transition."""
        safe_error = redact_text(error)
        self._state.update_status(camera_id, status, safe_error)
        self._ws.publish_from_thread(
            {
                "type": "camera_status",
                "camera": camera_id,
                "status": status,
                "error": safe_error,
            }
        )

    def _save_review_face(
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
