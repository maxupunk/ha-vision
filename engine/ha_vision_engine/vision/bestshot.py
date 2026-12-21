"""IoU face tracking, best-shot selection, and per-person recognition cooldown."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import FaceQuality, Match, VisionSettings
from ha_vision_engine.vision.geometry import align_face, compute_iou
from ha_vision_engine.vision.protocols import FaceDetection
from ha_vision_engine.vision.quality import evaluate_face_quality, to_grayscale


@dataclass(frozen=True)
class BestShotCandidate:
    """Winning raw candidate selected from a face track before embedding/encoding."""

    track_id: int
    ts: float
    bbox: tuple[int, int, int, int]
    landmarks: NDArray[np.float32]
    aligned_bgr: NDArray[np.uint8]
    frame_bgr: NDArray[np.uint8]
    quality: FaceQuality


@dataclass
class _FaceTrack:
    track_id: int
    first_ts: float
    last_ts: float
    last_bbox: tuple[int, int, int, int]
    last_landmarks: NDArray[np.float32]
    last_aligned_gray: NDArray[np.uint8]
    candidate_count: int = 0
    best_candidate: BestShotCandidate | None = None
    recognized: bool = False


class BestShotSelector:
    """Tracks faces across frames via IoU and selects the best still sharp shot per track.

    For each track, candidates are collected over ``settings.best_shot_window_s`` seconds
    or up to ``max_candidates`` (default 10) observations, whichever comes first. Only
    candidates passing all quality gates can win, and each track is recognized at most once.
    """

    def __init__(
        self,
        settings: VisionSettings,
        *,
        iou_threshold: float = 0.3,
        max_candidates: int = 10,
        stale_timeout_s: float = 1.5,
    ) -> None:
        self._settings = settings
        self._iou_threshold = float(iou_threshold)
        self._max_candidates = max(1, int(max_candidates))
        self._stale_timeout_s = max(0.1, float(stale_timeout_s))
        self._tracks: dict[int, _FaceTrack] = {}
        self._next_track_id = 1

    def update_settings(self, settings: VisionSettings) -> None:
        """Apply updated quality and window thresholds."""
        self._settings = settings

    def reset(self) -> None:
        """Clear all active face tracks."""
        self._tracks.clear()

    def process_frame(
        self,
        frame_bgr: NDArray[np.uint8],
        detections: list[FaceDetection],
        ts: float,
    ) -> list[BestShotCandidate]:
        """Update face tracks with ``detections`` at ``ts`` and return finalized best shots."""
        ready: list[BestShotCandidate] = []
        matched_track_ids: set[int] = set()
        active_tracks = list(self._tracks.values())

        # Greedy best-IoU association between incoming detections and existing tracks
        det_to_track: dict[int, _FaceTrack] = {}
        pairs: list[tuple[float, int, _FaceTrack]] = []
        for det_idx, det in enumerate(detections):
            for track in active_tracks:
                iou = compute_iou(det.bbox, track.last_bbox)
                if iou >= self._iou_threshold:
                    pairs.append((iou, det_idx, track))
        pairs.sort(key=lambda item: item[0], reverse=True)

        used_dets: set[int] = set()
        for _iou, det_idx, track in pairs:
            if det_idx in used_dets or track.track_id in matched_track_ids:
                continue
            det_to_track[det_idx] = track
            used_dets.add(det_idx)
            matched_track_ids.add(track.track_id)

        for det_idx, det in enumerate(detections):
            aligned_bgr = align_face(frame_bgr, det.landmarks)
            aligned_gray = to_grayscale(aligned_bgr)
            track = det_to_track.get(det_idx)

            if track is None:
                quality = evaluate_face_quality(
                    bbox=det.bbox,
                    det_score=det.score,
                    landmarks=det.landmarks,
                    aligned_bgr=aligned_bgr,
                    settings=self._settings,
                    prev_landmarks=None,
                    prev_aligned_gray=None,
                    static=False,
                )
                track = _FaceTrack(
                    track_id=self._next_track_id,
                    first_ts=ts,
                    last_ts=ts,
                    last_bbox=det.bbox,
                    last_landmarks=det.landmarks.copy(),
                    last_aligned_gray=aligned_gray,
                    candidate_count=1,
                )
                self._next_track_id += 1
                self._tracks[track.track_id] = track
                matched_track_ids.add(track.track_id)
            else:
                quality = evaluate_face_quality(
                    bbox=det.bbox,
                    det_score=det.score,
                    landmarks=det.landmarks,
                    aligned_bgr=aligned_bgr,
                    settings=self._settings,
                    prev_landmarks=track.last_landmarks,
                    prev_aligned_gray=track.last_aligned_gray,
                    static=False,
                )
                track.last_ts = ts
                track.last_bbox = det.bbox
                track.last_landmarks = det.landmarks.copy()
                track.last_aligned_gray = aligned_gray
                track.candidate_count += 1

            if not track.recognized and quality.passed:
                candidate = BestShotCandidate(
                    track_id=track.track_id,
                    ts=ts,
                    bbox=det.bbox,
                    landmarks=det.landmarks.copy(),
                    aligned_bgr=aligned_bgr,
                    frame_bgr=frame_bgr,
                    quality=quality,
                )
                if (
                    track.best_candidate is None
                    or candidate.quality.score > track.best_candidate.quality.score
                ):
                    track.best_candidate = candidate

            if not track.recognized and track.best_candidate is not None:
                window_elapsed = (ts - track.first_ts) >= self._settings.best_shot_window_s
                enough_samples = track.candidate_count >= self._max_candidates
                if window_elapsed or enough_samples:
                    ready.append(track.best_candidate)
                    track.recognized = True
                    track.best_candidate = None

        # Expire stale tracks and flush any un-recognized passing best shot before dropping
        expired_ids: list[int] = []
        for track_id, track in self._tracks.items():
            if track_id in matched_track_ids:
                continue
            if (ts - track.last_ts) >= self._stale_timeout_s:
                if not track.recognized and track.best_candidate is not None:
                    ready.append(track.best_candidate)
                    track.recognized = True
                    track.best_candidate = None
                expired_ids.append(track_id)
            elif (
                not track.recognized
                and track.best_candidate is not None
                and (ts - track.first_ts) >= self._settings.best_shot_window_s
            ):
                ready.append(track.best_candidate)
                track.recognized = True
                track.best_candidate = None

        for track_id in expired_ids:
            self._tracks.pop(track_id, None)

        return ready

    def flush_all(self) -> list[BestShotCandidate]:
        """Immediately finalize and return all pending passing best shots across active tracks."""
        ready: list[BestShotCandidate] = []
        for track in self._tracks.values():
            if not track.recognized and track.best_candidate is not None:
                ready.append(track.best_candidate)
                track.recognized = True
                track.best_candidate = None
        self._tracks.clear()
        return ready


class RecognitionCooldown:
    """Suppresses redundant recognition events per ``(camera_id, person_id)``.

    A repeat recognition for the same person on the same camera within
    ``cooldown_s`` seconds is suppressed unless the match confidence improves.
    """

    def __init__(self, cooldown_s: float = 30.0) -> None:
        self._cooldown_s = max(0.0, float(cooldown_s))
        self._last_seen: dict[tuple[str, str], tuple[float, float]] = {}

    def update_cooldown(self, cooldown_s: float) -> None:
        self._cooldown_s = max(0.0, float(cooldown_s))

    def should_emit(self, camera_id: str, match: Match, ts: float) -> bool:
        """Return True if this recognition event should be emitted, recording state if so."""
        if match.person_id is None:
            return True
        key = (camera_id, match.person_id)
        prev = self._last_seen.get(key)
        if prev is not None:
            prev_ts, prev_score = prev
            if (ts - prev_ts) < self._cooldown_s and match.score <= prev_score + 1e-6:
                return False
        self._last_seen[key] = (ts, float(match.score))
        return True

    def clear_camera(self, camera_id: str) -> None:
        keys = [k for k in self._last_seen if k[0] == camera_id]
        for key in keys:
            self._last_seen.pop(key, None)
