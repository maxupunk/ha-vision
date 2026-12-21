"""VisionEngine: central coordinator for cameras, serialized inference, and face analysis."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import (
    CameraConfig,
    FaceMatcher,
    FaceShot,
    FaceValidationError,
    Match,
    MissingEnvVarError,
    ModelsNotLoadedError,
    VisionEngineProtocol,
    VisionEvents,
    VisionSettings,
    expand_env_placeholders,
    redact_text,
)
from ha_vision_engine.vision.backends import load_openvino_backends
from ha_vision_engine.vision.bestshot import BestShotCandidate, BestShotSelector
from ha_vision_engine.vision.camera_worker import CameraWorker, InferenceProxy
from ha_vision_engine.vision.geometry import (
    align_face,
    crop_face_with_margin,
    decode_jpeg,
    encode_jpeg,
    encode_snapshot_jpeg,
)
from ha_vision_engine.vision.protocols import (
    FaceDetection,
    FaceDetector,
    FaceEmbedder,
    FrameReaderFactory,
    PersonDetection,
    PersonDetector,
)
from ha_vision_engine.vision.quality import evaluate_face_quality
from ha_vision_engine.vision.stream import (
    FFmpegFrameReaderFactory,
    clear_hwaccel_fallback_cache,
)

logger = logging.getLogger(__name__)


def _requires_worker_restart(old: CameraConfig, new: CameraConfig) -> bool:
    """Return True if changing from ``old`` to ``new`` requires rebuilding FFmpeg readers."""
    return (
        old.detect_url != new.detect_url
        or old.record_url != new.record_url
        or old.fps != new.fps
        or old.face_fps != new.face_fps
    )


class VisionEngine(VisionEngineProtocol):
    """Coordinates per-camera workers, a single serialized inference thread, and static analysis."""

    def __init__(
        self,
        settings: VisionSettings,
        events: VisionEvents,
        matcher: FaceMatcher,
        *,
        models_dir: str | Path | None = None,
        person_detector: PersonDetector | None = None,
        face_detector: FaceDetector | None = None,
        face_embedder: FaceEmbedder | None = None,
        reader_factory: FrameReaderFactory | None = None,
    ) -> None:
        self._lock = threading.RLock()
        self._settings = settings
        self._events = events
        self._matcher = matcher
        self._models_dir = models_dir
        self._reader_factory: FrameReaderFactory = reader_factory or FFmpegFrameReaderFactory()

        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ha-vision-infer")
        self._stopped = False

        self._person_detector = person_detector
        self._face_detector = face_detector
        self._face_embedder = face_embedder
        self._models_loaded = False
        self._resolved_device = settings.device
        self._load_error: str | None = None

        if (
            self._person_detector is not None
            and self._face_detector is not None
            and self._face_embedder is not None
        ):
            self._models_loaded = True
            self._resolved_device = getattr(
                self._person_detector, "resolved_device", settings.device
            )
        else:
            self._load_backends(settings.device)

        self._inference = InferenceProxy(
            detect_persons=self._detect_persons,
            detect_faces=self._detect_faces,
            embed_face=self._embed_face,
        )

        self._cameras: dict[str, CameraConfig] = {}
        self._workers: dict[str, CameraWorker] = {}

    def _load_backends(self, device: str) -> None:
        try:
            bundle = load_openvino_backends(device=device, models_dir=self._models_dir)
        except Exception as exc:
            self._models_loaded = False
            self._load_error = str(exc)
            logger.error("Failed to load OpenVINO vision models: %s", exc)
            return
        self._person_detector = bundle.person_detector
        self._face_detector = bundle.face_detector
        self._face_embedder = bundle.face_embedder
        self._resolved_device = bundle.resolved_device
        self._models_loaded = True
        self._load_error = None

    def _ensure_models(self) -> tuple[PersonDetector, FaceDetector, FaceEmbedder]:
        if (
            not self._models_loaded
            or self._person_detector is None
            or self._face_detector is None
            or self._face_embedder is None
        ):
            raise ModelsNotLoadedError(
                f"Vision models are not loaded: {self._load_error or 'unavailable'}"
            )
        return self._person_detector, self._face_detector, self._face_embedder

    def _detect_persons(
        self,
        frame_bgr: NDArray[np.uint8],
        conf_threshold: float,
    ) -> list[PersonDetection]:
        person_det, _, _ = self._ensure_models()
        return self._executor.submit(person_det.detect, frame_bgr, conf_threshold).result()

    def _detect_faces(
        self,
        frame_bgr: NDArray[np.uint8],
        score_threshold: float,
    ) -> list[FaceDetection]:
        _, face_det, _ = self._ensure_models()
        return self._executor.submit(face_det.detect, frame_bgr, score_threshold).result()

    def _embed_face(self, aligned_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        _, _, face_emb = self._ensure_models()
        return self._executor.submit(face_emb.embed, aligned_bgr).result()

    def apply_cameras(self, cameras: list[CameraConfig]) -> None:
        """Reconcile running camera workers against ``cameras``."""
        new_map = {cam.id: cam for cam in cameras}
        to_stop: list[CameraWorker] = []
        to_start: list[CameraWorker] = []

        with self._lock:
            if self._stopped:
                return
            # Stop removed cameras
            for cam_id in list(self._workers.keys()):
                if cam_id not in new_map:
                    to_stop.append(self._workers.pop(cam_id))
                    self._cameras.pop(cam_id, None)

            for cam_id, cam_cfg in new_map.items():
                old_cfg = self._cameras.get(cam_id)
                existing_worker = self._workers.get(cam_id)
                self._cameras[cam_id] = cam_cfg

                if existing_worker is None or old_cfg is None:
                    worker = self._build_worker(cam_cfg)
                    self._workers[cam_id] = worker
                    to_start.append(worker)
                elif _requires_worker_restart(old_cfg, cam_cfg):
                    to_stop.append(existing_worker)
                    worker = self._build_worker(cam_cfg)
                    self._workers[cam_id] = worker
                    to_start.append(worker)
                else:
                    existing_worker.update_config_in_place(cam_cfg)
                    if old_cfg.enabled != cam_cfg.enabled:
                        existing_worker.set_enabled(cam_cfg.enabled)

        for worker in to_stop:
            worker.stop()
        for worker in to_start:
            worker.start()

    def _build_worker(self, config: CameraConfig) -> CameraWorker:
        return CameraWorker(
            config=config,
            settings=self._settings,
            events=self._events,
            matcher=self._matcher,
            inference=self._inference,
            reader_factory=self._reader_factory,
        )

    def update_settings(self, settings: VisionSettings) -> None:
        """Apply updated global vision settings to the engine and all workers."""
        with self._lock:
            prev_hwaccel = self._settings.hwaccel
            self._settings = settings
            restart_workers = prev_hwaccel != settings.hwaccel
            workers = list(self._workers.values())

        set_threshold = getattr(self._matcher, "set_threshold", None)
        if callable(set_threshold):
            set_threshold(settings.recognition_threshold)

        if restart_workers:
            clear_hwaccel_fallback_cache()
            for worker in workers:
                worker.stop()
            stopped_set = set(workers)
            with self._lock:
                if self._stopped:
                    return
                extra_workers = [w for w in self._workers.values() if w not in stopped_set]
                current_cameras = list(self._cameras.values())
                self._workers.clear()
                new_workers = [self._build_worker(cam) for cam in current_cameras]
                for cam, worker in zip(current_cameras, new_workers, strict=True):
                    self._workers[cam.id] = worker
            for worker in extra_workers:
                worker.stop()
            for worker in new_workers:
                worker.start()
        else:
            for worker in workers:
                worker.update_settings(settings)

    def clear_cooldown(self, camera_id: str | None = None) -> None:
        """Clear recognition cooldown state for one camera or all cameras."""
        with self._lock:
            if camera_id is None:
                workers = list(self._workers.values())
            else:
                worker = self._workers.get(camera_id)
                workers = [worker] if worker is not None else []
        for worker in workers:
            worker.clear_cooldown()

    def set_enabled(self, camera_id: str, enabled: bool) -> None:
        """Enable or disable processing for a single configured camera."""
        with self._lock:
            cam = self._cameras.get(camera_id)
            worker = self._workers.get(camera_id)
            if cam is None or worker is None:
                raise KeyError(f"Unknown camera: {camera_id}")
            self._cameras[camera_id] = CameraConfig(
                id=cam.id,
                name=cam.name,
                detect_url=cam.detect_url,
                record_url=cam.record_url,
                fps=cam.fps,
                face_fps=cam.face_fps,
                enabled=enabled,
                person_confidence=cam.person_confidence,
                min_frames_on=cam.min_frames_on,
                off_delay_s=cam.off_delay_s,
                motion_threshold=cam.motion_threshold,
                heartbeat_s=cam.heartbeat_s,
            )
        worker.set_enabled(enabled)

    def identify(
        self,
        camera_id: str,
        duration_s: float = 3.0,
        *,
        connect_timeout_s: float = 6.0,
    ) -> list[tuple[FaceShot, Match]]:
        """Burst-read a camera for ``duration_s`` and return best passing faces with matches.

        Waits up to ``connect_timeout_s`` for the first frame to arrive (covering RTSP
        stream startup latency) before starting the ``duration_s`` burst capture window.
        Works even when the camera's continuous detection switch is disabled.
        """
        with self._lock:
            camera = self._cameras.get(camera_id)
            settings = self._settings
        if camera is None:
            raise KeyError(f"Unknown camera: {camera_id}")

        self._ensure_models()
        stream_url = camera.record_url or camera.detect_url
        try:
            # Pre-flight check only; expanded URL is never stored, logged, or returned.
            expand_env_placeholders(stream_url)
        except MissingEnvVarError as exc:
            err_msg = f"missing env {exc.env_var}"
            logger.error("Cannot identify camera %s: %s", camera_id, err_msg)
            self._events.on_camera_status(camera_id, "error", err_msg)
            return []

        reader = self._reader_factory.create(
            stream_url,
            camera.face_fps,
            hwaccel=settings.hwaccel,
            on_status=None,
        )
        selector = BestShotSelector(settings, require_bracket=False)
        candidates: list[BestShotCandidate] = []
        pre_thresh = min(0.25, max(0.05, settings.min_det_score * 0.5))
        burst_s = max(0.1, float(duration_s))
        wait_first_s = max(0.1, float(connect_timeout_s))

        reader.start()
        try:
            # Phase 1: wait for the first frame up to connect_timeout_s
            first_deadline = time.monotonic() + wait_first_s
            first_item: tuple[NDArray[np.uint8], float] | None = None
            while first_item is None:
                remaining = first_deadline - time.monotonic()
                if remaining <= 0.0:
                    break
                first_item = reader.read(timeout_s=min(0.25, remaining))

            if first_item is not None:
                frame_bgr, frame_ts = first_item
                detections = self._detect_faces(frame_bgr, pre_thresh)
                candidates.extend(selector.process_frame(frame_bgr, detections, frame_ts))

                # Phase 2: run the burst capture window starting from frame #1 arrival
                capture_deadline = time.monotonic() + burst_s
                while True:
                    remaining = capture_deadline - time.monotonic()
                    if remaining <= 0.0:
                        break
                    item = reader.read(timeout_s=min(0.25, remaining))
                    if item is None:
                        continue
                    frame_bgr, frame_ts = item
                    detections = self._detect_faces(frame_bgr, pre_thresh)
                    candidates.extend(selector.process_frame(frame_bgr, detections, frame_ts))

            candidates.extend(selector.flush_all())
        finally:
            reader.stop()

        results: list[tuple[FaceShot, Match]] = []
        for cand in candidates:
            if not cand.quality.passed:
                continue
            embedding = self._embed_face(cand.aligned_bgr)
            match = self._matcher.match(embedding)
            crop_bgr = crop_face_with_margin(cand.frame_bgr, cand.bbox)
            shot = FaceShot(
                camera_id=camera_id,
                ts=cand.ts,
                crop_jpeg=encode_jpeg(crop_bgr, quality=90),
                snapshot_jpeg=encode_snapshot_jpeg(cand.frame_bgr, quality=85),
                embedding=embedding,
                quality=cand.quality,
                bbox=cand.bbox,
            )
            results.append((shot, match))

        results.sort(key=lambda pair: pair[0].quality.score, reverse=True)
        return results

    def analyze_image(self, jpeg: bytes) -> list[FaceShot]:
        """Run static face detection, quality evaluation, and embedding extraction on a photo."""
        self._ensure_models()
        frame_bgr = decode_jpeg(jpeg)
        if frame_bgr is None:
            raise FaceValidationError("invalid_image", "Uploaded file is not a valid image.")

        with self._lock:
            settings = self._settings

        pre_thresh = min(0.25, max(0.05, settings.min_det_score * 0.5))
        detections = self._detect_faces(frame_bgr, pre_thresh)
        if not detections:
            return []

        now = time.time()
        snapshot_bytes = encode_snapshot_jpeg(frame_bgr, quality=90)
        shots: list[FaceShot] = []

        for det in detections:
            aligned_bgr = align_face(frame_bgr, det.landmarks)
            quality = evaluate_face_quality(
                bbox=det.bbox,
                det_score=det.score,
                landmarks=det.landmarks,
                aligned_bgr=aligned_bgr,
                settings=settings,
                static=True,
            )
            embedding = (
                self._embed_face(aligned_bgr)
                if quality.passed
                else np.zeros(512, dtype=np.float32)
            )
            crop_bgr = crop_face_with_margin(frame_bgr, det.bbox)
            shots.append(
                FaceShot(
                    camera_id="upload",
                    ts=now,
                    crop_jpeg=encode_jpeg(crop_bgr, quality=90),
                    snapshot_jpeg=snapshot_bytes,
                    embedding=embedding,
                    quality=quality,
                    bbox=det.bbox,
                )
            )

        shots.sort(key=lambda s: (s.quality.passed, s.quality.score), reverse=True)
        return shots

    def get_latest_frame_jpeg(self, camera_id: str) -> bytes | None:
        """Return the latest live camera frame as JPEG bytes, or ``None`` if unavailable."""
        with self._lock:
            worker = self._workers.get(camera_id)
        if worker is None:
            return None
        return worker.get_latest_frame_jpeg()

    def health(self) -> dict[str, Any]:
        """Return diagnostic health snapshot of loaded models, device, and camera workers."""
        with self._lock:
            cameras_status = {
                cam_id: {
                    "status": worker.status,
                    "error": redact_text(worker.error) if worker.error else None,
                }
                for cam_id, worker in self._workers.items()
            }
            return {
                "models_loaded": self._models_loaded,
                "device": self._resolved_device,
                "requested_device": self._settings.device,
                "cameras_count": len(self._cameras),
                "cameras": cameras_status,
                "load_error": self._load_error,
            }

    def stop(self) -> None:
        """Stop all camera workers and shut down the serialized inference executor."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
            workers = list(self._workers.values())
            self._workers.clear()

        for worker in workers:
            worker.stop()
        self._executor.shutdown(wait=True)
