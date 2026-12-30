"""Face tracking, 3-frame bracketed best-shot selection, and recognition cooldown/dedup."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import FaceQuality, Match, VisionSettings
from ha_vision_engine.vision.geometry import align_face, compute_iou, l2_normalize
from ha_vision_engine.vision.protocols import FaceDetection
from ha_vision_engine.vision.quality import (
    compute_quality_score,
    evaluate_face_quality,
    to_grayscale,
)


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


@dataclass(frozen=True)
class FaceObservation:
    """A tracked face as seen in the latest processed frame."""

    track_id: int
    bbox: tuple[int, int, int, int]
    quality: FaceQuality
    aligned_bgr: NDArray[np.uint8]


@dataclass
class _FaceTrack:
    track_id: int
    first_ts: float
    last_ts: float
    last_bbox: tuple[int, int, int, int]
    last_landmarks: NDArray[np.float32]
    last_aligned_gray: NDArray[np.uint8]
    candidate_count: int = 0
    pending_candidate: BestShotCandidate | None = None
    best_candidate: BestShotCandidate | None = None
    recognized: bool = False


class BestShotSelector:
    """Tracks faces across frames and selects the best still sharp shot per track.

    When ``require_bracket=True`` (default for continuous camera streams), a candidate
    at frame ``t`` must be still both entering (``t-1 -> t``) AND leaving (``t -> t+1``)
    before it can become an eligible ``best_candidate``, guaranteeing stillness before,
    during, and after shutter exposure. When ``require_bracket=False`` (e.g., short
    burst ``identify()``), a single verified low-motion transition ``t-1 -> t`` suffices.
    """

    def __init__(
        self,
        settings: VisionSettings,
        *,
        iou_threshold: float = 0.25,
        center_dist_ratio: float = 0.65,
        require_bracket: bool = True,
        max_candidates: int = 10,
        stale_timeout_s: float = 1.5,
    ) -> None:
        self._settings = settings
        self._iou_threshold = float(iou_threshold)
        self._center_dist_ratio = max(0.0, float(center_dist_ratio))
        self._require_bracket = bool(require_bracket)
        self._max_candidates = max(1, int(max_candidates))
        self._stale_timeout_s = max(0.1, float(stale_timeout_s))
        self._tracks: dict[int, _FaceTrack] = {}
        self._next_track_id = 1
        self._observations: list[FaceObservation] = []

    def update_settings(self, settings: VisionSettings) -> None:
        """Apply updated quality and window thresholds."""
        self._settings = settings

    @property
    def all_tracks_recognized(self) -> bool:
        """True when at least one track is active and every active track is recognized."""
        return bool(self._tracks) and all(track.recognized for track in self._tracks.values())

    @property
    def observations(self) -> list[FaceObservation]:
        """Faces seen in the latest processed frame."""
        return self._observations

    def reset(self) -> None:
        """Clear all active face tracks."""
        self._tracks.clear()
        self._observations = []

    def _association_priority(
        self,
        det_bbox: tuple[int, int, int, int],
        track_bbox: tuple[int, int, int, int],
    ) -> tuple[int, float, float] | None:
        """Return greedy match priority if boxes match by IoU or normalized center distance."""
        iou = compute_iou(det_bbox, track_bbox)
        det_w = max(1, det_bbox[2] - det_bbox[0])
        det_h = max(1, det_bbox[3] - det_bbox[1])
        trk_w = max(1, track_bbox[2] - track_bbox[0])
        trk_h = max(1, track_bbox[3] - track_bbox[1])
        scale = float(max(det_w, det_h, trk_w, trk_h))
        det_cx = 0.5 * (det_bbox[0] + det_bbox[2])
        det_cy = 0.5 * (det_bbox[1] + det_bbox[3])
        trk_cx = 0.5 * (track_bbox[0] + track_bbox[2])
        trk_cy = 0.5 * (track_bbox[1] + track_bbox[3])
        norm_dist = math.hypot(det_cx - trk_cx, det_cy - trk_cy) / scale

        if iou >= self._iou_threshold:
            return (1, iou, -norm_dist)
        if norm_dist <= self._center_dist_ratio:
            return (0, 1.0 - norm_dist, iou)
        return None

    def _consider_best(self, track: _FaceTrack, candidate: BestShotCandidate) -> None:
        if (
            track.best_candidate is None
            or candidate.quality.score > track.best_candidate.quality.score
        ):
            track.best_candidate = candidate

    def _resolve_pending(self, track: _FaceTrack, motion_next: float) -> None:
        """Confirm or discard ``track.pending_candidate`` using transition ``t -> t+1``."""
        pending = track.pending_candidate
        track.pending_candidate = None
        if pending is None or track.recognized:
            return
        if motion_next > self._settings.max_motion:
            return

        effective_motion = max(pending.quality.motion, motion_next)
        new_score = compute_quality_score(
            sharpness=pending.quality.sharpness,
            size=pending.quality.size,
            yaw=pending.quality.yaw,
            pitch=pending.quality.pitch,
            roll=pending.quality.roll,
            motion=effective_motion,
            settings=self._settings,
            static=False,
        )
        confirmed_quality = FaceQuality(
            sharpness=pending.quality.sharpness,
            size=pending.quality.size,
            yaw=pending.quality.yaw,
            roll=pending.quality.roll,
            motion=effective_motion,
            det_score=pending.quality.det_score,
            score=new_score,
            passed=True,
            reasons=(),
            pitch=pending.quality.pitch,
        )
        confirmed = BestShotCandidate(
            track_id=pending.track_id,
            ts=pending.ts,
            bbox=pending.bbox,
            landmarks=pending.landmarks,
            aligned_bgr=pending.aligned_bgr,
            frame_bgr=pending.frame_bgr,
            quality=confirmed_quality,
        )
        self._consider_best(track, confirmed)

    def process_frame(
        self,
        frame_bgr: NDArray[np.uint8],
        detections: list[FaceDetection],
        ts: float,
        *,
        mono_ts: float | None = None,
    ) -> list[BestShotCandidate]:
        """Update face tracks with ``detections`` at ``ts`` and return finalized best shots."""
        now_mono = float(ts) if mono_ts is None else float(mono_ts)
        ready: list[BestShotCandidate] = []
        matched_track_ids: set[int] = set()
        active_tracks = list(self._tracks.values())
        self._observations = []

        # Greedy association preferring IoU >= iou_threshold, falling back to center distance
        det_to_track: dict[int, _FaceTrack] = {}
        pairs: list[tuple[tuple[int, float, float], int, _FaceTrack]] = []
        for det_idx, det in enumerate(detections):
            for track in active_tracks:
                priority = self._association_priority(det.bbox, track.last_bbox)
                if priority is not None:
                    pairs.append((priority, det_idx, track))
        pairs.sort(key=lambda item: item[0], reverse=True)

        used_dets: set[int] = set()
        for _priority, det_idx, track in pairs:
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
                    first_ts=now_mono,
                    last_ts=now_mono,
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
                if self._require_bracket:
                    self._resolve_pending(track, quality.motion)
                track.last_ts = now_mono
                track.last_bbox = det.bbox
                track.last_landmarks = det.landmarks.copy()
                track.last_aligned_gray = aligned_gray
                track.candidate_count += 1

            self._observations.append(
                FaceObservation(track.track_id, det.bbox, quality, aligned_bgr)
            )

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
                if self._require_bracket:
                    track.pending_candidate = candidate
                else:
                    self._consider_best(track, candidate)

            if not track.recognized and track.best_candidate is not None:
                window_elapsed = (now_mono - track.first_ts) >= self._settings.best_shot_window_s
                enough_samples = track.candidate_count >= self._max_candidates
                if window_elapsed or enough_samples:
                    ready.append(track.best_candidate)
                    track.recognized = True
                    track.best_candidate = None
                    track.pending_candidate = None

        # Expire stale tracks and flush any confirmed passing best shot before dropping.
        # Unconfirmed pending_candidates are NEVER emitted on expiry.
        expired_ids: list[int] = []
        for track_id, track in self._tracks.items():
            if track_id in matched_track_ids:
                continue
            if (now_mono - track.last_ts) >= self._stale_timeout_s:
                if not track.recognized and track.best_candidate is not None:
                    ready.append(track.best_candidate)
                    track.recognized = True
                    track.best_candidate = None
                track.pending_candidate = None
                expired_ids.append(track_id)
            elif (
                not track.recognized
                and track.best_candidate is not None
                and (now_mono - track.first_ts) >= self._settings.best_shot_window_s
            ):
                ready.append(track.best_candidate)
                track.recognized = True
                track.best_candidate = None
                track.pending_candidate = None

        for track_id in expired_ids:
            self._tracks.pop(track_id, None)

        return ready

    def flush_all(self) -> list[BestShotCandidate]:
        """Finalize and return all confirmed passing best shots across active tracks.

        Tracks with only 1 frame or unconfirmed ``pending_candidate`` shots are never emitted.
        """
        ready: list[BestShotCandidate] = []
        for track in self._tracks.values():
            if not track.recognized and track.best_candidate is not None:
                ready.append(track.best_candidate)
                track.recognized = True
                track.best_candidate = None
            track.pending_candidate = None
        self._tracks.clear()
        return ready


class RecognitionCooldown:
    """Suppresses redundant recognition events per camera for known and unknown faces.

    - Known faces: per ``(camera_id, person_id)``, suppressed within ``cooldown_s``
      unless match score improves by at least ``known_score_delta`` (default ``+0.05``).
    - Unknown faces (``match.person_id is None``) when ``embedding`` is supplied:
      tracks recent unknown ``(ts, embedding, quality_score)`` entries per camera within
      ``cooldown_s``. If an active entry has cosine similarity ``>= 0.65``, suppresses
      unless ``quality_score >= prev_quality_score + 0.08``.
    """

    def __init__(
        self,
        cooldown_s: float = 30.0,
        *,
        known_score_delta: float = 0.05,
        unknown_similarity_threshold: float = 0.65,
        unknown_quality_delta: float = 0.08,
    ) -> None:
        self._cooldown_s = max(0.0, float(cooldown_s))
        self._known_score_delta = max(0.0, float(known_score_delta))
        self._unknown_similarity_threshold = float(unknown_similarity_threshold)
        self._unknown_quality_delta = float(unknown_quality_delta)
        self._last_seen: dict[tuple[str, str], tuple[float, float]] = {}
        self._recent_unknowns: dict[str, list[tuple[float, NDArray[np.float32], float]]] = {}

    def update_cooldown(self, cooldown_s: float) -> None:
        self._cooldown_s = max(0.0, float(cooldown_s))

    def should_emit(
        self,
        camera_id: str,
        match: Match,
        ts: float | None = None,
        *,
        embedding: NDArray[np.float32] | None = None,
        quality_score: float = 0.0,
        mono_ts: float | None = None,
    ) -> bool:
        """Return True if this recognition event should be emitted, recording state if so."""
        now = (
            mono_ts
            if mono_ts is not None
            else (time.monotonic() if ts is None else float(ts))
        )
        if match.person_id is None:
            return self._should_emit_unknown(camera_id, now, embedding, quality_score)

        key = (camera_id, match.person_id)
        prev = self._last_seen.get(key)
        if prev is not None:
            prev_ts, prev_score = prev
            if (now - prev_ts) < self._cooldown_s and match.score < (
                prev_score + self._known_score_delta - 1e-9
            ):
                return False
        self._last_seen[key] = (now, float(match.score))
        return True

    def _should_emit_unknown(
        self,
        camera_id: str,
        ts: float,
        embedding: NDArray[np.float32] | None,
        quality_score: float,
    ) -> bool:
        if embedding is None:
            return True

        emb = l2_normalize(embedding)
        entries = self._recent_unknowns.get(camera_id, [])
        active = [entry for entry in entries if (ts - entry[0]) < self._cooldown_s]

        best_idx: int | None = None
        best_sim = -1.0
        for idx, (_prev_ts, prev_emb, _prev_q) in enumerate(active):
            sim = float(np.dot(emb, prev_emb))
            if sim >= self._unknown_similarity_threshold and sim > best_sim:
                best_sim = sim
                best_idx = idx

        if best_idx is not None:
            _prev_ts, _prev_emb, prev_q = active[best_idx]
            if quality_score >= prev_q + self._unknown_quality_delta - 1e-9:
                active[best_idx] = (ts, emb, float(quality_score))
                self._recent_unknowns[camera_id] = active
                return True
            self._recent_unknowns[camera_id] = active
            return False

        active.append((ts, emb, float(quality_score)))
        self._recent_unknowns[camera_id] = active
        return True

    def clear_camera(self, camera_id: str) -> None:
        keys = [k for k in self._last_seen if k[0] == camera_id]
        for key in keys:
            self._last_seen.pop(key, None)
        self._recent_unknowns.pop(camera_id, None)

    def clear(self) -> None:
        """Clear all known and unknown cooldown state across all cameras."""
        self._last_seen.clear()
        self._recent_unknowns.clear()
