"""Thread-safe runtime state tracker for cameras and latest snapshots."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ha_vision_engine.contracts import CameraConfig


@dataclass
class CameraRuntimeState:
    """Mutable in-memory runtime state for a single camera."""

    occupancy: bool = False
    person_count: int = 0
    status: str = "starting"
    error: str | None = None
    last_face: dict[str, Any] | None = None
    latest_person_jpeg: bytes | None = None
    latest_face_jpeg: bytes | None = None

    def to_snapshot_dict(self) -> dict[str, Any]:
        """Serialize public state for WebSocket ``snapshot`` messages."""
        return {
            "occupancy": self.occupancy,
            "person_count": self.person_count,
            "status": self.status,
            "error": self.error,
            "last_face": dict(self.last_face) if self.last_face is not None else None,
        }


class RuntimeStateStore:
    """Thread-safe registry of per-camera runtime state and latest JPEG buffers."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cameras: dict[str, CameraRuntimeState] = {}

    def sync_cameras(self, cameras: Iterable[CameraConfig]) -> None:
        """Reconcile tracked cameras with the active configuration list."""
        cam_list = list(cameras)
        active_ids = {c.id for c in cam_list}
        with self._lock:
            for removed_id in list(self._cameras):
                if removed_id not in active_ids:
                    del self._cameras[removed_id]
            for cam in cam_list:
                existing = self._cameras.get(cam.id)
                if existing is None:
                    self._cameras[cam.id] = CameraRuntimeState(
                        status="starting" if cam.enabled else "disabled",
                    )
                elif not cam.enabled:
                    existing.status = "disabled"
                    existing.occupancy = False
                    existing.person_count = 0
                    existing.error = None

    def set_enabled(self, camera_id: str, enabled: bool) -> None:
        """Update cached status when a camera is toggled on/off."""
        with self._lock:
            state = self._cameras.setdefault(camera_id, CameraRuntimeState())
            if enabled:
                if state.status == "disabled":
                    state.status = "starting"
            else:
                state.status = "disabled"
                state.occupancy = False
                state.person_count = 0
                state.error = None

    def update_state(self, camera_id: str, occupancy: bool, person_count: int) -> None:
        """Update occupancy and person count."""
        with self._lock:
            state = self._cameras.setdefault(camera_id, CameraRuntimeState())
            state.occupancy = bool(occupancy)
            state.person_count = int(person_count)

    def set_latest_person_jpeg(self, camera_id: str, jpeg: bytes) -> None:
        """Store latest person detection snapshot JPEG."""
        with self._lock:
            state = self._cameras.setdefault(camera_id, CameraRuntimeState())
            state.latest_person_jpeg = jpeg

    def set_latest_face(
        self,
        camera_id: str,
        *,
        crop_jpeg: bytes,
        last_face: dict[str, Any] | None = None,
    ) -> None:
        """Store latest face crop JPEG and optional last_face metadata."""
        with self._lock:
            state = self._cameras.setdefault(camera_id, CameraRuntimeState())
            state.latest_face_jpeg = crop_jpeg
            if last_face is not None:
                state.last_face = dict(last_face)

    def update_status(self, camera_id: str, status: str, error: str | None) -> None:
        """Update camera stream status and error message."""
        with self._lock:
            state = self._cameras.setdefault(camera_id, CameraRuntimeState())
            state.status = status
            state.error = error
            if status in ("offline", "disabled", "error"):
                state.occupancy = False
                state.person_count = 0

    def get_latest_jpeg(self, camera_id: str, kind: str) -> bytes | None:
        """Fetch latest cached JPEG (``person`` or ``face``) for a camera."""
        with self._lock:
            state = self._cameras.get(camera_id)
            if state is None:
                return None
            if kind == "person":
                return state.latest_person_jpeg
            if kind == "face":
                return state.latest_face_jpeg
            return None

    def build_snapshot_message(self) -> dict[str, Any]:
        """Build the initial WebSocket ``snapshot`` payload."""
        with self._lock:
            return {
                "type": "snapshot",
                "cameras": {
                    cam_id: state.to_snapshot_dict()
                    for cam_id, state in self._cameras.items()
                },
            }
