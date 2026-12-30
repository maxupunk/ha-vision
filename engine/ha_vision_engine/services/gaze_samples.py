"""Examples of right and wrong gaze detections, kept to tune the gaze limits."""

from __future__ import annotations

import json
import threading
from pathlib import Path

from ha_vision_engine.contracts import FaceShot

from .errors import NotFoundError

RECENT_GAZES = 20
MAX_SAMPLES_PER_LABEL = 300


class GazeSampleStore:
    """Holds the latest gazes in memory and writes to disk only those that get a label.

    Files go to ``<data_dir>/gaze/{intended,unintended}/<camera>-<ms>.{jpg,json}``. Only the newest
    ``max_samples`` of each label are kept.
    """

    def __init__(self, data_dir: Path, *, max_samples: int = MAX_SAMPLES_PER_LABEL) -> None:
        self._root = data_dir / "gaze"
        self._max_samples = max_samples
        self._recent: dict[tuple[str, float], FaceShot] = {}
        self._lock = threading.Lock()

    def remember(self, shot: FaceShot) -> None:
        """Keep a gaze until someone says whether it was intended."""
        with self._lock:
            self._recent[(shot.camera_id, shot.ts)] = shot
            if len(self._recent) > RECENT_GAZES:
                del self._recent[next(iter(self._recent))]

    def label(self, camera_id: str, ts: float, *, intended: bool) -> str:
        """Save the gaze reported at ``ts`` and return its label."""
        label = "intended" if intended else "unintended"
        with self._lock:
            shot = self._recent.pop((camera_id, ts), None)
            if shot is None:
                raise NotFoundError(f"No recent gaze at {ts} on camera {camera_id!r}.")
            folder = self._root / label
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{camera_id}-{int(ts * 1000)}.jpg"
            target.write_bytes(shot.snapshot_jpeg)
            target.with_suffix(".json").write_text(
                json.dumps(
                    {
                        "camera": camera_id,
                        "ts": ts,
                        "intended": intended,
                        "bbox": [int(v) for v in shot.bbox],
                        "quality": shot.quality.to_dict(),
                    }
                ),
                encoding="utf-8",
            )
            self._prune(folder)
        return label

    def _prune(self, folder: Path) -> None:
        images = sorted(folder.glob("*.jpg"), key=lambda path: path.stat().st_mtime_ns)
        for image in images[: -self._max_samples]:
            image.unlink(missing_ok=True)
            image.with_suffix(".json").unlink(missing_ok=True)
