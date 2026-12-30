"""Per-camera worker orchestrating dual-stream capture, occupancy, and best-shot recognition."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import (
    CameraConfig,
    CameraStatus,
    FaceMatcher,
    FaceShot,
    Match,
    VisionEvents,
    VisionSettings,
)
from ha_vision_engine.vision.attention import AttentionTracker
from ha_vision_engine.vision.bestshot import (
    BestShotCandidate,
    BestShotSelector,
    FaceObservation,
    RecognitionCooldown,
)
from ha_vision_engine.vision.geometry import (
    crop_face_with_margin,
    encode_jpeg,
    encode_snapshot_jpeg,
)
from ha_vision_engine.vision.motion import MotionPrefilter
from ha_vision_engine.vision.occupancy import OccupancyTracker
from ha_vision_engine.vision.protocols import (
    FaceDetection,
    FrameReader,
    FrameReaderFactory,
    PersonDetection,
)

logger = logging.getLogger(__name__)

RECORD_STREAM_TAIL_S = 5.0
RECORD_STREAM_WARMUP_S = 0.5
SNAPSHOT_CACHE_TTL_S = 1.0
RECOGNIZED_FACE_INTERVAL_S = 1.0
ATTENTION_FACE_INTERVAL_S = 0.4
RECORD_BURST_MAX_S = 20.0
RECORD_RECOGNIZED_GRACE_S = 2.0
RECORD_RECHECK_INTERVAL_S = 60.0


class RecordBurstController:
    """Manages on-demand 4K record-stream bursts to eliminate idle FFmpeg CPU/RAM.

    Opens the dedicated high-res stream on occupancy arrival, person-count increase, or
    periodic recheck (only while unrecognized). Closes it promptly once all active face
    tracks are recognized (after ``recognized_grace_s``) or after ``burst_max_s`` so
    prolonged room occupancy keeps only the lightweight substream running.
    """

    def __init__(
        self,
        *,
        burst_max_s: float = RECORD_BURST_MAX_S,
        recognized_grace_s: float = RECORD_RECOGNIZED_GRACE_S,
        recheck_interval_s: float = RECORD_RECHECK_INTERVAL_S,
    ) -> None:
        self._burst_max_s = max(0.0, float(burst_max_s))
        self._recognized_grace_s = max(0.0, float(recognized_grace_s))
        self._recheck_interval_s = max(0.0, float(recheck_interval_s))
        self._burst_active = False
        self._burst_started_at: float | None = None
        self._recognized_at: float | None = None
        self._last_burst_ended_at: float | None = None
        self._peak_persons = 0
        self._session_recognized = False

    @property
    def active(self) -> bool:
        return self._burst_active

    @property
    def session_recognized(self) -> bool:
        return self._session_recognized

    def reset(self) -> None:
        """Clear all burst and occupancy-session state."""
        self._burst_active = False
        self._burst_started_at = None
        self._recognized_at = None
        self._last_burst_ended_at = None
        self._peak_persons = 0
        self._session_recognized = False

    def _start_burst(self, now: float) -> None:
        self._burst_active = True
        self._burst_started_at = now
        self._recognized_at = None

    def on_occupancy(
        self,
        *,
        occupied: bool,
        person_count: int,
        turned_on: bool,
        now: float,
    ) -> bool:
        """Update burst eligibility from a substream occupancy tick."""
        if not occupied:
            return False
        if turned_on:
            self._peak_persons = max(1, person_count)
            self._session_recognized = False
            self._last_burst_ended_at = None
            self._start_burst(now)
            return True
        if person_count > self._peak_persons:
            self._peak_persons = person_count
            self._start_burst(now)
            return True
        if (
            not self._burst_active
            and not self._session_recognized
            and self._recheck_interval_s > 0.0
            and self._last_burst_ended_at is not None
            and (now - self._last_burst_ended_at) >= self._recheck_interval_s
        ):
            self._start_burst(now)
            return True
        return self._burst_active

    def on_face_finalized(self) -> None:
        """Record that at least one face shot passed and was processed in this session."""
        self._session_recognized = True

    def should_close_burst(self, *, all_tracks_recognized: bool, now: float) -> bool:
        """Return True when the active 4K burst should close to save resources."""
        if not self._burst_active:
            return False
        if all_tracks_recognized:
            if self._recognized_at is None:
                self._recognized_at = now
            if (now - self._recognized_at) >= self._recognized_grace_s:
                self._burst_active = False
                self._recognized_at = None
                self._last_burst_ended_at = now
                self._session_recognized = True
                return True
        else:
            self._recognized_at = None

        if (
            self._burst_max_s > 0.0
            and self._burst_started_at is not None
            and (now - self._burst_started_at) >= self._burst_max_s
        ):
            self._burst_active = False
            self._recognized_at = None
            self._last_burst_ended_at = now
            return True
        return False


class InferenceProxy:
    """Serialized facade over person detection, face detection, and face embedding."""

    def __init__(
        self,
        detect_persons: Callable[[NDArray[np.uint8], float], list[PersonDetection]],
        detect_faces: Callable[[NDArray[np.uint8], float], list[FaceDetection]],
        embed_face: Callable[[NDArray[np.uint8]], NDArray[np.float32]],
    ) -> None:
        self.detect_persons = detect_persons
        self.detect_faces = detect_faces
        self.embed_face = embed_face


class CameraWorker:
    """Dedicated thread processing one camera with optional substream + main-stream split."""

    def __init__(
        self,
        config: CameraConfig,
        settings: VisionSettings,
        events: VisionEvents,
        matcher: FaceMatcher,
        inference: InferenceProxy,
        reader_factory: FrameReaderFactory,
        *,
        record_tail_s: float = RECORD_STREAM_TAIL_S,
        record_warmup_s: float = RECORD_STREAM_WARMUP_S,
        snapshot_cache_ttl_s: float = SNAPSHOT_CACHE_TTL_S,
        recognized_face_interval_s: float = RECOGNIZED_FACE_INTERVAL_S,
        record_burst_max_s: float = RECORD_BURST_MAX_S,
        record_recognized_grace_s: float = RECORD_RECOGNIZED_GRACE_S,
        record_recheck_interval_s: float = RECORD_RECHECK_INTERVAL_S,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._lock = threading.RLock()
        self._frame_lock = threading.Lock()
        self._config = config
        self._settings = settings
        self._events = events
        self._matcher = matcher
        self._inference = inference
        self._reader_factory = reader_factory
        self._record_tail_s = max(0.0, float(record_tail_s))
        self._record_warmup_s = max(0.0, float(record_warmup_s))
        self._snapshot_cache_ttl_s = max(0.0, float(snapshot_cache_ttl_s))
        self._recognized_face_interval_s = max(0.0, float(recognized_face_interval_s))
        self._clock = clock

        self._motion = MotionPrefilter(
            motion_threshold=config.motion_threshold,
            heartbeat_s=config.heartbeat_s,
        )
        self._occupancy = OccupancyTracker(
            min_frames_on=config.min_frames_on,
            off_delay_s=config.off_delay_s,
        )
        self._best_shot = BestShotSelector(settings)
        self._attention = AttentionTracker()
        self._cooldown = RecognitionCooldown(settings.recognition_cooldown_s)
        self._burst = RecordBurstController(
            burst_max_s=record_burst_max_s,
            recognized_grace_s=record_recognized_grace_s,
            recheck_interval_s=record_recheck_interval_s,
        )

        self._status: CameraStatus = "disabled" if not config.enabled else "starting"
        self._error: str | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._detect_reader: FrameReader | None = None
        self._record_reader: FrameReader | None = None
        self._record_first_ts: float | None = None
        self._record_first_mono: float | None = None
        self._face_active: bool = False
        self._off_ts: float | None = None
        self._off_mono: float | None = None
        self._last_face_infer_mono: float | None = None
        self._last_face_infer_ts: float | None = None

        self._latest_frame_bgr: NDArray[np.uint8] | None = None
        self._latest_frame_seq: int = 0
        self._cached_jpeg: bytes | None = None
        self._cached_jpeg_seq: int = -1
        self._cached_jpeg_quality: int = -1
        self._cached_jpeg_mono: float = 0.0

    @property
    def config(self) -> CameraConfig:
        with self._lock:
            return self._config

    @property
    def status(self) -> CameraStatus:
        with self._lock:
            return self._status

    @property
    def error(self) -> str | None:
        with self._lock:
            return self._error

    def _set_status(self, status: CameraStatus, error: str | None = None) -> None:
        reset_record = False
        with self._lock:
            if status in ("offline", "error"):
                self._occupancy.reset()
                self._motion.reset()
                self._best_shot.reset()
                self._attention.reset()
                self._burst.reset()
                self._face_active = False
                self._off_ts = None
                self._off_mono = None
                self._last_face_infer_mono = None
                self._last_face_infer_ts = None
                reset_record = True
            if status == self._status and error == self._error:
                changed = False
            else:
                self._status = status
                self._error = error
                changed = True
            cam_id = self._config.id
        if reset_record:
            self._stop_record_reader()
        if not changed:
            return
        try:
            self._events.on_camera_status(cam_id, status, error)
        except Exception:
            logger.exception("Error dispatching on_camera_status for camera %s", cam_id)

    def start(self) -> None:
        with self._lock:
            if not self._config.enabled:
                self._status = "disabled"
                self._error = None
                self._events.on_camera_status(self._config.id, "disabled", None)
                return
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name=f"cam-worker-{self._config.id}",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._stop_readers()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=3.0)
        self._thread = None

    def _store_latest_frame(self, frame_bgr: NDArray[np.uint8]) -> None:
        with self._frame_lock:
            self._latest_frame_bgr = frame_bgr
            self._latest_frame_seq += 1

    def _clear_latest_frame(self) -> None:
        with self._frame_lock:
            self._latest_frame_bgr = None
            self._cached_jpeg = None
            self._cached_jpeg_seq = -1

    def get_latest_frame_jpeg(self, quality: int = 80) -> bytes | None:
        """Return latest decoded frame as JPEG, caching encodes for ``snapshot_cache_ttl_s``."""
        now = time.monotonic()
        with self._frame_lock:
            frame = self._latest_frame_bgr
            seq = self._latest_frame_seq
            if frame is None:
                return None
            if (
                self._cached_jpeg is not None
                and self._cached_jpeg_quality == quality
                and (
                    self._cached_jpeg_seq == seq
                    or (now - self._cached_jpeg_mono) < self._snapshot_cache_ttl_s
                )
            ):
                return self._cached_jpeg

        jpeg = encode_jpeg(frame, quality=quality)
        with self._frame_lock:
            self._cached_jpeg = jpeg
            self._cached_jpeg_seq = seq
            self._cached_jpeg_quality = quality
            self._cached_jpeg_mono = now
        return jpeg

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            if self._config.enabled == enabled:
                return
            self._config = replace(self._config, enabled=enabled)

        if enabled:
            self.start()
        else:
            self.stop()
            with self._lock:
                was_occupied = self._occupancy.occupied
                self._motion.reset()
                self._occupancy.reset()
                self._best_shot.reset()
                self._attention.reset()
                self._burst.reset()
                self._face_active = False
                self._off_ts = None
                self._off_mono = None
                self._last_face_infer_mono = None
                self._last_face_infer_ts = None
            self._clear_latest_frame()
            if was_occupied:
                self._emit_state(False, 0, self._clock())
            self._set_status("disabled", None)

    def clear_cooldown(self) -> None:
        """Clear recognition cooldown state for this camera worker."""
        with self._lock:
            self._cooldown.clear()

    def update_config_in_place(self, config: CameraConfig) -> None:
        """Update non-stream camera parameters without tearing down active readers."""
        with self._lock:
            self._config = config
            self._motion.update_params(config.motion_threshold, config.heartbeat_s)
            self._occupancy.update_params(config.min_frames_on, config.off_delay_s)

    def update_settings(self, settings: VisionSettings) -> None:
        with self._lock:
            self._settings = settings
            self._best_shot.update_settings(settings)
            self._cooldown.update_cooldown(settings.recognition_cooldown_s)

    def _stop_record_reader(self) -> None:
        with self._lock:
            reader = self._record_reader
            self._record_reader = None
            self._record_first_ts = None
            self._record_first_mono = None
            cam_id = self._config.id
        if reader is not None:
            try:
                reader.stop()
            except Exception:
                logger.exception("Failed stopping record stream for camera %s", cam_id)

    def _stop_readers(self) -> None:
        self._stop_record_reader()
        with self._lock:
            detect = self._detect_reader
            self._detect_reader = None
            cam_id = self._config.id
        if detect is not None:
            try:
                detect.stop()
            except Exception:
                logger.exception("Failed stopping detect stream for camera %s", cam_id)

    def _get_record_reader(self) -> FrameReader | None:
        with self._lock:
            return self._record_reader

    def _ensure_record_reader(self) -> None:
        with self._lock:
            if self._stop_event.is_set() or self._record_reader is not None:
                return
            cfg = self._config
            hwaccel = self._settings.hwaccel
        if not cfg.record_url or cfg.record_url == cfg.detect_url:
            return
        reader = self._reader_factory.create(
            cfg.record_url,
            cfg.face_fps,
            hwaccel=hwaccel,
            on_status=None,
        )
        reader.start()
        discard_reader = False
        with self._lock:
            if self._stop_event.is_set() or self._record_reader is not None:
                discard_reader = True
            else:
                self._record_first_ts = None
                self._record_first_mono = None
                self._record_reader = reader
        if discard_reader:
            try:
                reader.stop()
            except Exception:
                logger.exception("Failed stopping surplus record stream for camera %s", cfg.id)

    def _is_record_warming_up(self, rec_ts: float) -> bool:
        """Skip initial record-stream frames to avoid H.264 decoder/auto-exposure smear."""
        if self._record_warmup_s <= 0.0:
            return False
        now_mono = time.monotonic()
        if self._record_first_ts is None:
            self._record_first_ts = rec_ts
            self._record_first_mono = now_mono
            return True
        elapsed_ts = rec_ts - self._record_first_ts
        elapsed_mono = (
            now_mono - self._record_first_mono if self._record_first_mono is not None else 0.0
        )
        return max(elapsed_ts, elapsed_mono) < self._record_warmup_s

    def _emit_state(self, occupancy: bool, person_count: int, ts: float) -> None:
        try:
            self._events.on_state(self._config.id, occupancy, person_count, ts)
        except Exception:
            logger.exception("Error dispatching on_state for camera %s", self._config.id)

    def _emit_person_detected(self, count: int, frame_bgr: NDArray[np.uint8], ts: float) -> None:
        try:
            snapshot_jpeg = encode_jpeg(frame_bgr, quality=85)
            self._events.on_person_detected(self._config.id, count, snapshot_jpeg, ts)
        except Exception:
            logger.exception("Error dispatching on_person_detected for camera %s", self._config.id)

    def _finalize_candidates(
        self,
        candidates: list[BestShotCandidate],
        *,
        mono_ts: float | None = None,
    ) -> None:
        if not candidates:
            return
        cam_id = self._config.id
        for cand in candidates:
            if not cand.quality.passed:
                continue
            try:
                embedding = self._inference.embed_face(cand.aligned_bgr)
                match: Match = self._matcher.match(embedding)
                with self._lock:
                    should_emit = self._cooldown.should_emit(
                        cam_id,
                        match,
                        cand.ts,
                        embedding=embedding,
                        quality_score=cand.quality.score,
                        mono_ts=mono_ts,
                    )
                if not should_emit:
                    continue
                shot = self._make_shot(cand, cand.frame_bgr, cand.ts, embedding)
                self._events.on_best_face(shot, match)
                with self._lock:
                    self._burst.on_face_finalized()
            except Exception:
                logger.exception("Error finalizing best face shot for camera %s", cam_id)

    def _make_shot(
        self,
        face: BestShotCandidate | FaceObservation,
        frame_bgr: NDArray[np.uint8],
        ts: float,
        embedding: NDArray[np.float32],
    ) -> FaceShot:
        return FaceShot(
            camera_id=self._config.id,
            ts=ts,
            crop_jpeg=encode_jpeg(crop_face_with_margin(frame_bgr, face.bbox), quality=90),
            snapshot_jpeg=encode_snapshot_jpeg(frame_bgr, quality=85),
            embedding=embedding,
            quality=face.quality,
            bbox=face.bbox,
        )

    def _should_run_face_inference(self, frame_ts: float) -> bool:
        """Throttle face detection once all tracks are recognized (less if watching for gaze)."""
        with self._lock:
            interval_s = self._recognized_face_interval_s
            if self._config.attention:
                interval_s = min(interval_s, ATTENTION_FACE_INTERVAL_S)
            if interval_s <= 0.0:
                return True
            if not (self._occupancy.occupied and self._best_shot.all_tracks_recognized):
                return True
            last_mono = self._last_face_infer_mono
            last_ts = self._last_face_infer_ts
        if last_mono is None:
            return True
        elapsed_mono = time.monotonic() - last_mono
        elapsed_ts = (frame_ts - last_ts) if last_ts is not None else 0.0
        return max(elapsed_mono, elapsed_ts) >= interval_s

    def _process_face_frame(
        self,
        frame_bgr: NDArray[np.uint8],
        ts: float,
        *,
        mono_ts: float | None = None,
    ) -> None:
        if not self._should_run_face_inference(ts):
            return
        now_mono = time.monotonic()
        with self._lock:
            self._last_face_infer_mono = now_mono
            self._last_face_infer_ts = ts
            min_det_score = self._settings.min_det_score
        pre_thresh = min(0.25, max(0.05, min_det_score * 0.5))
        detections = self._inference.detect_faces(frame_bgr, pre_thresh)
        with self._lock:
            ready = self._best_shot.process_frame(frame_bgr, detections, ts, mono_ts=mono_ts)
        self._finalize_candidates(ready, mono_ts=mono_ts)
        self._check_attention(frame_bgr, ts, mono_ts=mono_ts)

    def _check_attention(
        self, frame_bgr: NDArray[np.uint8], ts: float, *, mono_ts: float | None
    ) -> None:
        """Report known people who keep looking at the camera."""
        with self._lock:
            if not self._config.attention:
                self._attention.reset()
                return
            faces = {face.track_id: face for face in self._best_shot.observations}
            due = self._attention.update(
                ((face.track_id, face.quality) for face in faces.values()),
                ts if mono_ts is None else mono_ts,
            )
        for track_id in due:
            try:
                face = faces[track_id]
                embedding = self._inference.embed_face(face.aligned_bgr)
                match = self._matcher.match(embedding)
                if match.person_id is None:
                    continue
                self._attention.confirm(track_id)
                shot = self._make_shot(face, frame_bgr, ts, embedding)
                self._events.on_attention(shot, match)
            except Exception:
                logger.exception("Error checking attention for camera %s", self._config.id)

    def _run_loop(self) -> None:
        with self._lock:
            cfg = self._config
            hwaccel = self._settings.hwaccel

        detect_reader = self._reader_factory.create(
            cfg.detect_url,
            cfg.fps,
            hwaccel=hwaccel,
            on_status=self._set_status,
        )
        with self._lock:
            if self._stop_event.is_set():
                return
            self._detect_reader = detect_reader
        detect_reader.start()
        use_mono_intervals = bool(getattr(detect_reader, "uses_monotonic_intervals", False))

        try:
            while not self._stop_event.is_set():
                with self._lock:
                    cfg = self._config

                has_dedicated_record = bool(cfg.record_url and cfg.record_url != cfg.detect_url)
                rec_reader = self._get_record_reader() if has_dedicated_record else None
                read_timeout = 0.05 if (has_dedicated_record and rec_reader is not None) else 0.25

                detect_item = detect_reader.read(timeout_s=read_timeout)
                frame_ts_seen: float | None = None

                if detect_item is not None:
                    frame_bgr, frame_ts = detect_item
                    frame_ts_seen = frame_ts
                    mono_now = time.monotonic() if use_mono_intervals else None
                    self._store_latest_frame(frame_bgr)
                    with self._lock:
                        is_occ_or_pending = self._occupancy.occupied or self._occupancy.pending_on
                        should_run, _motion = self._motion.should_infer(
                            frame_bgr,
                            frame_ts,
                            is_occupied=is_occ_or_pending,
                            mono_ts=mono_now,
                        )
                    if should_run:
                        persons = self._inference.detect_persons(frame_bgr, cfg.person_confidence)
                        with self._lock:
                            prev_count = self._occupancy.person_count
                            occ = self._occupancy.update(len(persons), frame_ts, mono_ts=mono_now)
                            if occ.turned_on or occ.person_count > prev_count:
                                # Immediately restore full 5 Hz face detection on new arrival
                                self._last_face_infer_mono = None
                                self._last_face_infer_ts = None
                            if occ.occupancy:
                                self._face_active = True
                                self._off_ts = None
                                self._off_mono = None
                            elif occ.turned_off and self._face_active:
                                self._off_ts = frame_ts
                                self._off_mono = time.monotonic()
                            burst_ts = mono_now if mono_now is not None else frame_ts
                            want_record = self._burst.on_occupancy(
                                occupied=occ.occupancy,
                                person_count=occ.person_count,
                                turned_on=occ.turned_on,
                                now=burst_ts,
                            ) or (cfg.attention and occ.occupancy)
                        if occ.changed:
                            self._emit_state(occ.occupancy, occ.person_count, frame_ts)
                        if (
                            occ.occupancy
                            and len(persons) > 0
                            and (occ.turned_on or occ.count_changed)
                        ):
                            self._emit_person_detected(len(persons), frame_bgr, frame_ts)
                        if occ.occupancy and has_dedicated_record and want_record:
                            self._ensure_record_reader()

                    # Single-stream fallback: run face pipeline on detect frame while active
                    with self._lock:
                        single_face_active = not has_dedicated_record and self._face_active
                    if single_face_active:
                        self._process_face_frame(frame_bgr, frame_ts, mono_ts=mono_now)

                # Dual-stream path: pull high-res face frames while record reader is active
                rec_reader = self._get_record_reader() if has_dedicated_record else None
                if has_dedicated_record and rec_reader is not None:
                    rec_item = rec_reader.read(timeout_s=0.02)
                    rec_burst_ts: float | None = None
                    if rec_item is not None:
                        rec_frame, rec_ts = rec_item
                        frame_ts_seen = rec_ts
                        rec_mono = (
                            time.monotonic()
                            if bool(getattr(rec_reader, "uses_monotonic_intervals", False))
                            else None
                        )
                        rec_burst_ts = rec_mono if rec_mono is not None else rec_ts
                        self._store_latest_frame(rec_frame)
                        if not self._is_record_warming_up(rec_ts):
                            self._process_face_frame(rec_frame, rec_ts, mono_ts=rec_mono)
                    elif use_mono_intervals:
                        rec_burst_ts = time.monotonic()
                    elif frame_ts_seen is not None:
                        rec_burst_ts = frame_ts_seen

                    if rec_burst_ts is not None:
                        with self._lock:
                            close_burst = (
                                self._occupancy.occupied
                                and not self._config.attention
                                and self._burst.should_close_burst(
                                    all_tracks_recognized=self._best_shot.all_tracks_recognized,
                                    now=rec_burst_ts,
                                )
                            )
                            flushed_burst = self._best_shot.flush_all() if close_burst else []
                            if close_burst:
                                self._last_face_infer_mono = None
                                self._last_face_infer_ts = None
                        if close_burst:
                            flush_mono = time.monotonic() if use_mono_intervals else None
                            self._finalize_candidates(flushed_burst, mono_ts=flush_mono)
                            self._stop_record_reader()

                # Shut down face tracking / record stream once occupancy OFF + tail elapsed
                with self._lock:
                    should_check_tail = not self._occupancy.occupied and self._face_active
                    off_ts = self._off_ts
                    off_mono = self._off_mono
                if should_check_tail:
                    ts_elapsed = (
                        frame_ts_seen is not None
                        and off_ts is not None
                        and (frame_ts_seen - off_ts) >= self._record_tail_s
                    )
                    mono_elapsed = (
                        off_mono is not None
                        and (time.monotonic() - off_mono) >= self._record_tail_s
                    )
                    if ts_elapsed or mono_elapsed:
                        with self._lock:
                            flushed = self._best_shot.flush_all()
                            self._burst.reset()
                            self._face_active = False
                            self._off_ts = None
                            self._off_mono = None
                            self._last_face_infer_mono = None
                            self._last_face_infer_ts = None
                        flush_mono = time.monotonic() if use_mono_intervals else None
                        self._finalize_candidates(flushed, mono_ts=flush_mono)
                        self._stop_record_reader()
        except Exception as exc:
            logger.exception("Unhandled error in camera worker %s", self._config.id)
            self._set_status("error", str(exc))
        finally:
            self._stop_readers()
