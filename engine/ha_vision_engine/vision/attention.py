"""Detects a face that keeps looking at the camera (sustained gaze), per face track."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ha_vision_engine.contracts import FaceQuality

# Faces the detector is not sure about; blur and motion do not matter to tell a gaze.
_UNRELIABLE = frozenset({"not_frontal", "too_small", "low_confidence"})


@dataclass
class _Gaze:
    since: float
    last_seen: float
    last_attempt: float | None = None
    confirmed: bool = False


class AttentionTracker:
    """Reports each face once it has looked at the camera for ``hold_s``.

    ``update`` returns the tracks whose identity should be checked now. Call ``confirm`` when
    the person is known; otherwise the track is offered again after ``retry_s`` while the gaze
    lasts. Looking away for longer than ``gap_s`` ends the gaze and re-arms the track.
    ``max_yaw`` and ``max_pitch`` are stricter than the recognition ones: a face turned aside or
    down to a workbench can be recognized, but is not looking at the camera.
    """

    def __init__(
        self,
        *,
        hold_s: float = 1.0,
        gap_s: float = 0.8,
        retry_s: float = 1.0,
        max_yaw: float = 0.12,
        max_pitch: float = 0.15,
    ) -> None:
        self._hold_s = hold_s
        self._gap_s = gap_s
        self._retry_s = retry_s
        self._max_yaw = max_yaw
        self._max_pitch = max_pitch
        self._gazes: dict[int, _Gaze] = {}

    def reset(self) -> None:
        """Forget every gaze."""
        self._gazes.clear()

    def confirm(self, track_id: int) -> None:
        """Stop offering this track until the person looks away."""
        if (gaze := self._gazes.get(track_id)) is not None:
            gaze.confirmed = True

    def update(self, faces: Iterable[tuple[int, FaceQuality]], now: float) -> list[int]:
        """Register the faces of one frame and return the tracks due for identification."""
        due: list[int] = []
        for track_id, quality in faces:
            if not self._is_looking(quality):
                continue
            gaze = self._gazes.get(track_id)
            if gaze is None or now - gaze.last_seen > self._gap_s:
                self._gazes[track_id] = _Gaze(since=now, last_seen=now)
                continue
            gaze.last_seen = now
            if gaze.confirmed or now - gaze.since < self._hold_s:
                continue
            if gaze.last_attempt is None or now - gaze.last_attempt >= self._retry_s:
                gaze.last_attempt = now
                due.append(track_id)
        self._gazes = {
            track_id: gaze
            for track_id, gaze in self._gazes.items()
            if now - gaze.last_seen <= self._gap_s
        }
        return due

    def _is_looking(self, quality: FaceQuality) -> bool:
        return (
            _UNRELIABLE.isdisjoint(quality.reasons)
            and quality.yaw <= self._max_yaw
            and quality.pitch <= self._max_pitch
        )
