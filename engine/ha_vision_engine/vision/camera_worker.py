"""Per-camera worker orchestrating dual-stream capture, occupancy, and best-shot recognition."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable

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
from ha_vision_engine.vision.bestshot import (
    BestShotCandidate,
    BestShotSelector,
    RecognitionCooldown,
)
from ha_vision_engine.vision.geometry import crop_face_with_margin, encode_jpeg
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
        self._cooldown = RecognitionCooldown(settings.recognition_cooldown_s)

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
        with self._lock:
            if status == self._status and error == self._error:
                return
            self._status = status
            self._error = error
            cam_id = self._config.id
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
            self._config = CameraConfig(
                id=self._config.id,
                name=self._config.name,
                detect_url=self._config.detect_url,
                record_url=self._config.record_url,
                fps=self._config.fps,
                face_fps=self._config.face_fps,
                enabled=enabled,
                person_confidence=self._config.person_confidence,
                min_frames_on=self._config.min_frames_on,
                off_delay_s=self._config.off_delay_s,
                motion_threshold=self._config.motion_threshold,
                heartbeat_s=self._config.heartbeat_s,
            )

        if enabled:
            self.start()
        else:
            was_occupied = self._occupancy.occupied
            self.stop()
            self._motion.reset()
            self._occupancy.reset()
            self._best_shot.reset()
            self._clear_latest_frame()
            self._face_active = False
            self._off_ts = None
            self._off_mono = None
            if was_occupied:
                self._emit_state(False, 0, self._clock())
            self._set_status("disabled", None)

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
        reader = self._record_reader
        self._record_reader = None
        self._record_first_ts = None
        self._record_first_mono = None
        if reader is not None:
            try:
                reader.stop()
            except Exception:
                logger.exception("Failed stopping record stream for camera %s", self._config.id)

    def _stop_readers(self) -> None:
        self._stop_record_reader()
        detect = self._detect_reader
        self._detect_reader = None
        if detect is not None:
            try:
                detect.stop()
            except Exception:
                logger.exception("Failed stopping detect stream for camera %s", self._config.id)

    def _ensure_record_reader(self) -> None:
        with self._lock:
            cfg = self._config
            hwaccel = self._settings.hwaccel
        if not cfg.record_url or cfg.record_url == cfg.detect_url:
            return
        if self._record_reader is not None:
            return
        reader = self._reader_factory.create(
            cfg.record_url,
            cfg.face_fps,
            hwaccel=hwaccel,
            on_status=None,
        )
        reader.start()
        self._record_first_ts = None
        self._record_first_mono = None
        self._record_reader = reader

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

    def _finalize_candidates(self, candidates: list[BestShotCandidate]) -> None:
        if not candidates:
            return
        cam_id = self._config.id
        for cand in candidates:
            if not cand.quality.passed:
                continue
            try:
                embedding = self._inference.embed_face(cand.aligned_bgr)
                match: Match = self._matcher.match(embedding)
                if not self._cooldown.should_emit(
                    cam_id,
                    match,
                    cand.ts,
                    embedding=embedding,
                    quality_score=cand.quality.score,
                ):
                    continue
                crop_bgr = crop_face_with_margin(cand.frame_bgr, cand.bbox)
                shot = FaceShot(
                    camera_id=cam_id,
                    ts=cand.ts,
                    crop_jpeg=encode_jpeg(crop_bgr, quality=90),
                    snapshot_jpeg=encode_jpeg(cand.frame_bgr, quality=85),
                    embedding=embedding,
                    quality=cand.quality,
                    bbox=cand.bbox,
                )
                self._events.on_best_face(shot, match)
            except Exception:
                logger.exception("Error finalizing best face shot for camera %s", cam_id)

    def _process_face_frame(self, frame_bgr: NDArray[np.uint8], ts: float) -> None:
        with self._lock:
            min_det_score = self._settings.min_det_score
        pre_thresh = min(0.25, max(0.05, min_det_score * 0.5))
        detections = self._inference.detect_faces(frame_bgr, pre_thresh)
        ready = self._best_shot.process_frame(frame_bgr, detections, ts)
        self._finalize_candidates(ready)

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
        self._detect_reader = detect_reader
        detect_reader.start()

        try:
            while not self._stop_event.is_set():
                with self._lock:
                    cfg = self._config

                has_dedicated_record = bool(cfg.record_url and cfg.record_url != cfg.detect_url)
                read_timeout = (
                    0.05 if (has_dedicated_record and self._record_reader is not None) else 0.25
                )

                detect_item = detect_reader.read(timeout_s=read_timeout)
                frame_ts_seen: float | None = None

                if detect_item is not None:
                    frame_bgr, frame_ts = detect_item
                    frame_ts_seen = frame_ts
                    self._store_latest_frame(frame_bgr)
                    should_run, _motion = self._motion.should_infer(
                        frame_bgr,
                        frame_ts,
                        is_occupied=(self._occupancy.occupied or self._occupancy.pending_on),
                    )
                    if should_run:
                        persons = self._inference.detect_persons(frame_bgr, cfg.person_confidence)
                        occ = self._occupancy.update(len(persons), frame_ts)
                        if occ.changed:
                            self._emit_state(occ.occupancy, occ.person_count, frame_ts)
                        if (
                            occ.occupancy
                            and len(persons) > 0
                            and (occ.turned_on or occ.count_changed)
                        ):
                            self._emit_person_detected(len(persons), frame_bgr, frame_ts)
                        if occ.occupancy:
                            self._face_active = True
                            self._off_ts = None
                            self._off_mono = None
                            if has_dedicated_record:
                                self._ensure_record_reader()
                        elif occ.turned_off and self._face_active:
                            self._off_ts = frame_ts
                            self._off_mono = time.monotonic()

                    # Single-stream fallback: run face pipeline on detect frame while active
                    if not has_dedicated_record and self._face_active:
                        self._process_face_frame(frame_bgr, frame_ts)

                # Dual-stream path: pull high-res face frames while record reader is active
                if has_dedicated_record and self._record_reader is not None:
                    rec_item = self._record_reader.read(timeout_s=0.02)
                    if rec_item is not None:
                        rec_frame, rec_ts = rec_item
                        frame_ts_seen = rec_ts
                        self._store_latest_frame(rec_frame)
                        if not self._is_record_warming_up(rec_ts):
                            self._process_face_frame(rec_frame, rec_ts)

                # Shut down face tracking / record stream once occupancy OFF + tail elapsed
                if not self._occupancy.occupied and self._face_active:
                    ts_elapsed = (
                        frame_ts_seen is not None
                        and self._off_ts is not None
                        and (frame_ts_seen - self._off_ts) >= self._record_tail_s
                    )
                    mono_elapsed = (
                        self._off_mono is not None
                        and (time.monotonic() - self._off_mono) >= self._record_tail_s
                    )
                    if ts_elapsed or mono_elapsed:
                        flushed = self._best_shot.flush_all()
                        self._finalize_candidates(flushed)
                        self._stop_record_reader()
                        self._face_active = False
                        self._off_ts = None
                        self._off_mono = None
        except Exception as exc:
            logger.exception("Unhandled error in camera worker %s", self._config.id)
            self._set_status("error", str(exc))
        finally:
            self._stop_readers()
