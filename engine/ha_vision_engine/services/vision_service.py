"""Application service orchestrating storage, VisionEngine, FaceIndex, and WS events."""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import asdict, fields
from datetime import UTC, datetime
from typing import Any, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine import __version__
from ha_vision_engine.contracts import (
    CameraConfig,
    FaceMatcher,
    VisionEngineProtocol,
    VisionSettings,
    select_single_face,
)
from ha_vision_engine.store import (
    ConfigRepository,
    FaceRecord,
    FaceRepository,
    MediaStore,
    PersonRecord,
    PersonRepository,
    SampleRecord,
    SampleRepository,
    SampleSource,
)
from ha_vision_engine.store.repositories import DuplicatePersonError

from .errors import BadRequestError, ConflictError, InvalidInputError, NotFoundError
from .face_recorder import FaceObservationRecorder
from .gaze_samples import GazeSampleStore
from .state import RuntimeStateStore
from .ws_hub import WebSocketHub

logger = logging.getLogger(__name__)

MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MiB


@runtime_checkable
class FaceIndexProtocol(FaceMatcher, Protocol):
    """Protocol for a reloadable in-memory face embedding index."""

    def rebuild(
        self,
        samples_by_person: Mapping[str, Sequence[NDArray[np.float32]]],
    ) -> None: ...


class VisionService:
    """High-level application service cleanly separating business rules from HTTP/WS."""

    def __init__(
        self,
        *,
        config_repo: ConfigRepository,
        person_repo: PersonRepository,
        sample_repo: SampleRepository,
        face_repo: FaceRepository,
        media: MediaStore,
        state_store: RuntimeStateStore,
        ws_hub: WebSocketHub,
        face_index: FaceIndexProtocol,
        engine: VisionEngineProtocol,
        gaze_samples: GazeSampleStore,
        default_settings: VisionSettings | None = None,
        face_recorder: FaceObservationRecorder | None = None,
    ) -> None:
        self._config_repo = config_repo
        self._person_repo = person_repo
        self._sample_repo = sample_repo
        self._face_repo = face_repo
        self._media = media
        self._state_store = state_store
        self._ws_hub = ws_hub
        self._face_index = face_index
        self._engine = engine
        self._gaze_samples = gaze_samples
        self._face_recorder = face_recorder or FaceObservationRecorder(
            persons=person_repo,
            faces=face_repo,
            media=media,
            state_store=state_store,
        )

        self._config_lock = threading.RLock()
        self._assign_lock = threading.Lock()
        self._settings_lock = threading.RLock()
        self._settings: VisionSettings = default_settings or VisionSettings()
        self._cameras: list[CameraConfig] = []

    def initialize(self) -> None:
        """Load persisted config, hydrate latest faces, load samples, and sync VisionEngine."""
        with self._config_lock:
            saved_settings = self._config_repo.get_settings()
            settings = (
                _dict_to_settings(saved_settings, base=self._settings)
                if saved_settings is not None
                else self._settings
            )
            saved_cameras = self._config_repo.get_cameras()
            cameras = [_dict_to_camera(c) for c in saved_cameras]

            with self._settings_lock:
                self._settings = settings
                self._cameras = cameras

            self._sync_index_threshold(settings.recognition_threshold)
            self.reload_face_index()
            self._state_store.sync_cameras(cameras)
            self._hydrate_latest_faces(cameras)
            self._engine.update_settings(settings)
            self._engine.apply_cameras(list(cameras))

    def _hydrate_latest_faces(self, cameras: Sequence[CameraConfig]) -> None:
        """Restore per-camera ``last_face`` and crop JPEG from SQLite on startup."""
        configured_ids = {cam.id for cam in cameras}
        if not configured_ids:
            return
        latest_by_cam = self._face_repo.get_latest_by_camera()
        for cam_id, face in latest_by_cam.items():
            if cam_id not in configured_ids:
                continue
            crop_bytes = self._media.read_relative(face.crop_path)
            if crop_bytes is None:
                continue
            known = (
                face.predicted_person_id is not None
                and face.predicted_person_name is not None
            )
            last_face = {
                "person_id": face.predicted_person_id if known else None,
                "person": face.predicted_person_name if known else None,
                "confidence": round(float(face.confidence), 4),
                "known": known,
                "face_id": face.id,
                "ts": float(face.ts),
            }
            self._state_store.set_latest_face(
                cam_id,
                crop_jpeg=crop_bytes,
                last_face=last_face,
                ts=float(face.ts),
            )

    def get_current_settings(self) -> VisionSettings:
        """Return active VisionSettings (safe to call from worker threads)."""
        with self._settings_lock:
            return self._settings

    def reload_face_index(self) -> None:
        """Rebuild the in-memory FaceIndex instantaneously from SQLite samples."""
        samples_by_person = self._sample_repo.get_all_embeddings_by_person()
        self._face_index.rebuild(samples_by_person)

    # ------------------------------------------------------------------
    # Health & Config
    # ------------------------------------------------------------------

    def get_health(self) -> dict[str, Any]:
        """Return service health status and summary counts."""
        engine_health = self._engine.health()
        with self._settings_lock:
            cameras_count = len(self._cameras)
            default_device = self._settings.device
        return {
            "status": "ok",
            "version": __version__,
            "device": str(engine_health.get("device", default_device)),
            "models_loaded": bool(engine_health.get("models_loaded", False)),
            "cameras_count": cameras_count,
            "persons_count": self._person_repo.count(),
        }

    def get_config(self) -> dict[str, Any]:
        """Return current persisted settings and cameras."""
        with self._settings_lock:
            return {
                "settings": asdict(self._settings),
                "cameras": [asdict(cam) for cam in self._cameras],
            }

    def put_config(
        self,
        *,
        settings: VisionSettings,
        cameras: list[CameraConfig],
    ) -> dict[str, Any]:
        """Persist new settings and cameras and push live updates to VisionEngine."""
        seen_ids: set[str] = set()
        for cam in cameras:
            if cam.id in seen_ids:
                raise InvalidInputError(f"Duplicate camera id: {cam.id!r}")
            seen_ids.add(cam.id)

        settings_dict = asdict(settings)
        cameras_dicts = [asdict(cam) for cam in cameras]
        with self._config_lock:
            self._config_repo.save_settings(settings_dict)
            self._config_repo.save_cameras(cameras_dicts)

            with self._settings_lock:
                self._settings = settings
                self._cameras = list(cameras)

            self._sync_index_threshold(settings.recognition_threshold)
            self._state_store.sync_cameras(cameras)
            self._engine.update_settings(settings)
            self._engine.apply_cameras(list(cameras))

        return {"settings": settings_dict, "cameras": cameras_dicts}

    def patch_camera(self, camera_id: str, *, enabled: bool) -> dict[str, Any]:
        """Enable or disable a camera pipeline and persist the flag."""
        with self._config_lock:
            updated = self._config_repo.set_camera_enabled(camera_id, enabled)
            if updated is None:
                raise NotFoundError(f"Camera {camera_id!r} not found.")

            with self._settings_lock:
                self._cameras = [
                    _dict_to_camera(updated) if c.id == camera_id else c for c in self._cameras
                ]

            self._state_store.set_enabled(camera_id, enabled)
            self._engine.set_enabled(camera_id, enabled)
            return updated

    async def get_latest_camera_image(self, camera_id: str, kind: str) -> bytes:
        """Return the latest ``person``, ``face``, or live ``snapshot`` JPEG for a camera."""
        if kind == "snapshot":
            data = await asyncio.to_thread(self._engine.get_latest_frame_jpeg, camera_id)
        elif kind in ("person", "face"):
            data = self._state_store.get_latest_jpeg(camera_id, kind)
        else:
            raise BadRequestError(f"Unsupported camera image kind: {kind!r}")
        if data is None:
            raise NotFoundError(f"No latest {kind} image available for camera {camera_id!r}.")
        return data

    # ------------------------------------------------------------------
    # Camera Actions (Identify & Capture Sample)
    # ------------------------------------------------------------------

    async def identify_camera(
        self,
        camera_id: str,
        *,
        duration_s: float = 3.0,
    ) -> dict[str, Any]:
        """Run on-demand identification on a camera (even if detection is disabled)."""
        self._require_camera(camera_id)
        pairs = await asyncio.to_thread(self._engine.identify, camera_id, duration_s)
        settings = self.get_current_settings()

        observations = [
            self._face_recorder.record(shot, match, settings)
            for shot, match in pairs
        ]

        if observations:
            best = observations[0]
            self._face_recorder.update_runtime_last_face(best)
            await self._ws_hub.broadcast(best.to_ws_event())

        if any(obs.face_id is not None for obs in observations):
            await self._ws_hub.broadcast({"type": "faces_changed"})

        return {
            "camera_id": camera_id,
            "results": [obs.to_identify_result_dict() for obs in observations],
        }

    async def capture_sample(
        self,
        camera_id: str,
        *,
        person_id: str,
        duration_s: float = 3.0,
    ) -> dict[str, Any]:
        """Capture a best-shot face from a camera and enroll it as a sample."""
        self._require_camera(camera_id)
        self._require_person(person_id)

        pairs = await asyncio.to_thread(self._engine.identify, camera_id, duration_s)
        shots = [shot for shot, _ in pairs]
        chosen = select_single_face(shots)

        sample = self._save_sample(
            person_id=person_id,
            source="camera",
            crop_jpeg=chosen.crop_jpeg,
            embedding=chosen.embedding,
            quality=chosen.quality.to_dict(),
        )
        self.reload_face_index()
        self._clear_engine_cooldown()
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return self._serialize_sample(sample)

    async def label_gaze(self, camera_id: str, *, ts: float, intended: bool) -> dict[str, Any]:
        """Save a reported gaze as an example of a right or wrong detection."""
        self._require_camera(camera_id)
        label = await asyncio.to_thread(
            self._gaze_samples.label, camera_id, ts, intended=intended
        )
        return {"camera_id": camera_id, "label": label}

    # ------------------------------------------------------------------
    # Persons & Samples
    # ------------------------------------------------------------------

    def list_persons(self) -> list[dict[str, Any]]:
        """List all enrolled persons."""
        return [self._serialize_person(p) for p in self._person_repo.list_persons()]

    async def create_person(
        self,
        *,
        name: str,
        person_entity_id: str | None = None,
    ) -> dict[str, Any]:
        """Create a new person and broadcast ``persons_changed``."""
        clean_name = name.strip()
        if not clean_name:
            raise InvalidInputError("Person name must not be empty.")
        try:
            person = self._person_repo.create_person(
                clean_name,
                person_entity_id=person_entity_id,
            )
        except DuplicatePersonError as exc:
            raise ConflictError(str(exc)) from exc
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return self._serialize_person(person)

    async def update_person(
        self,
        person_id: str,
        *,
        has_name: bool,
        name: str | None,
        has_person_entity_id: bool,
        person_entity_id: str | None,
    ) -> dict[str, Any]:
        """Update person fields and broadcast ``persons_changed``."""
        kwargs: dict[str, Any] = {}
        if has_name:
            if name is None or not name.strip():
                raise InvalidInputError("Person name must not be empty.")
            kwargs["name"] = name.strip()
        if has_person_entity_id:
            kwargs["person_entity_id"] = person_entity_id

        try:
            updated = self._person_repo.update_person(person_id, **kwargs)
        except DuplicatePersonError as exc:
            raise ConflictError(str(exc)) from exc
        if updated is None:
            raise NotFoundError(f"Person {person_id!r} not found.")
        self._clear_engine_cooldown()
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return self._serialize_person(updated)

    async def delete_person(self, person_id: str) -> dict[str, Any]:
        """Delete a person, all their samples and files, reload FaceIndex, broadcast."""
        deleted, crop_paths = self._person_repo.delete_person(person_id)
        if not deleted:
            raise NotFoundError(f"Person {person_id!r} not found.")
        for rel_path in crop_paths:
            self._media.delete_relative(rel_path)
        self.reload_face_index()
        self._clear_engine_cooldown()
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return {"status": "ok", "id": person_id}

    def list_samples(self, person_id: str) -> list[dict[str, Any]]:
        """List all enrolled samples for a given person."""
        self._require_person(person_id)
        samples = self._sample_repo.list_by_person(person_id)
        return [self._serialize_sample(s) for s in samples]

    async def upload_sample(
        self,
        person_id: str,
        *,
        image_bytes: bytes,
        source: SampleSource = "upload",
    ) -> dict[str, Any]:
        """Validate an uploaded image via static quality gates and enroll as sample."""
        self._require_person(person_id)
        if not image_bytes:
            raise InvalidInputError("Uploaded image file is empty.")
        if len(image_bytes) > MAX_UPLOAD_BYTES:
            raise InvalidInputError("Uploaded image exceeds maximum size (20 MB).")

        shots = await asyncio.to_thread(self._engine.analyze_image, image_bytes)
        chosen = select_single_face(shots)

        sample = self._save_sample(
            person_id=person_id,
            source=source,
            crop_jpeg=chosen.crop_jpeg,
            embedding=chosen.embedding,
            quality=chosen.quality.to_dict(),
        )
        self.reload_face_index()
        self._clear_engine_cooldown()
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return self._serialize_sample(sample)

    async def delete_sample(self, sample_id: str) -> dict[str, Any]:
        """Delete a sample, remove its crop image, reload FaceIndex, broadcast."""
        deleted = self._sample_repo.delete_sample(sample_id)
        if deleted is None:
            raise NotFoundError(f"Sample {sample_id!r} not found.")
        self._media.delete_relative(deleted.crop_path)
        self.reload_face_index()
        self._clear_engine_cooldown()
        await self._ws_hub.broadcast({"type": "persons_changed"})
        return {"status": "ok", "id": sample_id}

    # ------------------------------------------------------------------
    # Review Queue (Faces)
    # ------------------------------------------------------------------

    def list_faces(
        self,
        *,
        status: str = "pending",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return paginated review-queue faces."""
        items, total = self._face_repo.list_faces(status=status, limit=limit, offset=offset)
        return {
            "items": [self._serialize_face(f) for f in items],
            "total": total,
        }

    async def assign_face(
        self,
        face_id: str,
        *,
        person_id: str | None = None,
        new_person_name: str | None = None,
    ) -> dict[str, Any]:
        """Promote a review face to an enrolled sample and mark it assigned."""
        with self._assign_lock:
            face = self._face_repo.get_face(face_id)
            if face is None:
                raise NotFoundError(f"Face {face_id!r} not found.")
            if face.status == "assigned":
                raise ConflictError(f"Face {face_id!r} has already been assigned.")

            target_person: PersonRecord
            if person_id:
                target_person = self._require_person(person_id)
            elif new_person_name and new_person_name.strip():
                clean_name = new_person_name.strip()
                existing = self._person_repo.get_person_by_name(clean_name)
                if existing is not None:
                    target_person = existing
                else:
                    target_person = self._person_repo.create_person(clean_name)
            else:
                raise InvalidInputError("Provide either 'person_id' or 'new_person_name'.")

            crop_bytes = self._media.read_relative(face.crop_path)
            if crop_bytes is None:
                raise NotFoundError(f"Stored face crop for {face_id!r} is missing.")

            sample = self._save_sample(
                person_id=target_person.id,
                source="review",
                crop_jpeg=crop_bytes,
                embedding=face.embedding,
                quality=face.quality,
            )
            updated_face = self._face_repo.update_status(
                face_id,
                "assigned",
                predicted_person_id=target_person.id,
            )
            if updated_face is None:
                self._sample_repo.delete_sample(sample.id)
                self._media.delete_relative(sample.crop_path)
                raise NotFoundError(f"Face {face_id!r} not found.")

            refreshed_person = self._person_repo.get_person(target_person.id) or target_person
            self.reload_face_index()
            self._clear_engine_cooldown()
            updated_last_faces = self._state_store.update_last_face_assignment(
                face_id,
                person_id=refreshed_person.id,
                person_name=refreshed_person.name,
            )

        for cam_id, last_face in updated_last_faces:
            await self._ws_hub.broadcast(
                {
                    "type": "face_recognized",
                    "camera": cam_id,
                    **last_face,
                }
            )
        await self._ws_hub.broadcast({"type": "persons_changed"})
        await self._ws_hub.broadcast({"type": "faces_changed"})

        return {
            "face": self._serialize_face(updated_face),
            "person": self._serialize_person(refreshed_person),
            "sample": self._serialize_sample(sample),
        }

    async def discard_face(self, face_id: str) -> dict[str, Any]:
        """Mark a review face as discarded."""
        updated = self._face_repo.update_status(face_id, "discarded")
        if updated is None:
            raise NotFoundError(f"Face {face_id!r} not found.")
        await self._ws_hub.broadcast({"type": "faces_changed"})
        return self._serialize_face(updated)

    async def delete_face(self, face_id: str) -> dict[str, Any]:
        """Delete a review face and its stored crop/snapshot files."""
        deleted = self._face_repo.delete_face(face_id)
        if deleted is None:
            raise NotFoundError(f"Face {face_id!r} not found.")
        self._media.delete_relative(deleted.crop_path)
        self._media.delete_relative(deleted.snapshot_path)
        await self._ws_hub.broadcast({"type": "faces_changed"})
        return {"status": "ok", "id": face_id}

    # ------------------------------------------------------------------
    # Stored Images & Retention
    # ------------------------------------------------------------------

    def get_stored_image(self, kind: str, image_id: str) -> bytes:
        """Read a stored JPEG safely via MediaStore."""
        data = self._media.read_jpeg(kind, image_id)
        if data is None:
            raise NotFoundError(f"Image {kind}/{image_id}.jpg not found.")
        return data

    def run_retention_once(self, *, now: float | None = None) -> dict[str, int]:
        """Prune expired/overflow review faces and remove orphaned image files."""
        settings = self.get_current_settings()
        deleted_paths = self._face_repo.prune(
            retention_days=settings.retention_days,
            max_review_faces=settings.max_review_faces,
            now=now,
        )
        for rel_path in deleted_paths:
            self._media.delete_relative(rel_path)

        referenced = (
            self._sample_repo.list_referenced_paths() | self._face_repo.list_referenced_paths()
        )
        orphans_removed = self._media.cleanup_orphans(referenced, now=now)
        return {
            "pruned_files": len(deleted_paths),
            "orphans_removed": orphans_removed,
        }

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _require_camera(self, camera_id: str) -> CameraConfig:
        with self._settings_lock:
            for cam in self._cameras:
                if cam.id == camera_id:
                    return cam
        raise NotFoundError(f"Camera {camera_id!r} not found.")

    def _require_person(self, person_id: str) -> PersonRecord:
        person = self._person_repo.get_person(person_id)
        if person is None:
            raise NotFoundError(f"Person {person_id!r} not found.")
        return person

    def _save_sample(
        self,
        *,
        person_id: str,
        source: SampleSource,
        crop_jpeg: bytes,
        embedding: NDArray[np.float32],
        quality: dict[str, Any],
    ) -> SampleRecord:
        sample_id = uuid.uuid4().hex
        crop_path = self._media.save_jpeg("sample", sample_id, crop_jpeg)
        return self._sample_repo.create_sample(
            sample_id=sample_id,
            person_id=person_id,
            source=source,
            embedding=embedding,
            crop_path=crop_path,
            quality=quality,
        )

    def _clear_engine_cooldown(self) -> None:
        clear_fn = getattr(self._engine, "clear_cooldown", None)
        if callable(clear_fn):
            clear_fn()

    def _sync_index_threshold(self, threshold: float) -> None:
        setter = getattr(self._face_index, "set_threshold", None) or getattr(
            self._face_index, "update_threshold", None
        )
        if callable(setter):
            setter(threshold)

    @staticmethod
    def _serialize_person(person: PersonRecord) -> dict[str, Any]:
        return {
            "id": person.id,
            "name": person.name,
            "person_entity_id": person.person_entity_id,
            "sample_count": person.sample_count,
            "created_at": _format_iso_ts(person.created_at),
        }

    @staticmethod
    def _serialize_sample(sample: SampleRecord) -> dict[str, Any]:
        return {
            "id": sample.id,
            "person_id": sample.person_id,
            "source": sample.source,
            "quality": _normalize_quality(sample.quality),
            "created_at": _format_iso_ts(sample.created_at),
            "image_url": f"/api/images/sample/{sample.id}.jpg",
        }

    @staticmethod
    def _serialize_face(face: FaceRecord) -> dict[str, Any]:
        return {
            "id": face.id,
            "camera_id": face.camera_id,
            "ts": face.ts,
            "predicted_person_id": face.predicted_person_id,
            "predicted_person": face.predicted_person_name,
            "confidence": round(float(face.confidence), 4),
            "status": face.status,
            "quality": _normalize_quality(face.quality),
            "image_url": f"/api/images/face/{face.id}.jpg",
            "snapshot_url": f"/api/images/snapshot/{face.id}.jpg",
        }


def _normalize_quality(quality: Mapping[str, Any]) -> dict[str, Any]:
    normalized = dict(quality)
    if normalized.get("pitch") is None:
        normalized["pitch"] = 0.0
    return normalized


def _format_iso_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=UTC).isoformat()


def _dict_to_settings(
    data: dict[str, Any],
    *,
    base: VisionSettings | None = None,
) -> VisionSettings:
    defaults = asdict(base or VisionSettings())
    filtered = {k: v for k, v in data.items() if k in defaults and v is not None}
    defaults.update(filtered)
    return VisionSettings(**defaults)


def _dict_to_camera(data: dict[str, Any]) -> CameraConfig:
    allowed = {field.name for field in fields(CameraConfig)}
    filtered = {k: v for k, v in data.items() if k in allowed}
    return CameraConfig(**filtered)
