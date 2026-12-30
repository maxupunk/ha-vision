"""Bridge converting VisionEngine worker callbacks into storage & WS events."""

from __future__ import annotations

import logging
from collections.abc import Callable

from ha_vision_engine.contracts import CameraStatus, FaceShot, Match, VisionSettings
from ha_vision_engine.store import FaceRepository, MediaStore, PersonRepository

from .face_recorder import FaceObservationRecorder
from .gaze_samples import GazeSampleStore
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
        gaze_samples: GazeSampleStore,
        face_recorder: FaceObservationRecorder | None = None,
    ) -> None:
        self._state = state_store
        self._ws = ws_hub
        self._get_settings = get_settings
        self._gaze_samples = gaze_samples
        self._persons = persons
        self._recorder = face_recorder or FaceObservationRecorder(
            persons=persons,
            faces=faces,
            media=media,
            state_store=state_store,
        )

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
        obs = self._recorder.record(shot, match, self._get_settings())
        self._recorder.update_runtime_last_face(obs)
        self._ws.publish_from_thread(obs.to_ws_event())
        if obs.face_id is not None:
            self._ws.publish_from_thread({"type": "faces_changed"})

    def on_attention(self, shot: FaceShot, match: Match) -> None:
        """Announce that a known person keeps looking at the camera."""
        person = self._persons.get_person(match.person_id) if match.person_id else None
        if person is None:
            return
        self._gaze_samples.remember(shot)
        self._ws.publish_from_thread(
            {
                "type": "attention",
                "camera": shot.camera_id,
                "person_id": person.id,
                "person": person.name,
                "confidence": round(float(match.score), 4),
                "ts": shot.ts,
            }
        )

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
