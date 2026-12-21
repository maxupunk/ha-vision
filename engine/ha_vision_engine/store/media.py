"""Filesystem JPEG storage with path-traversal protection and orphan cleanup."""

from __future__ import annotations

import logging
import re
import time
from pathlib import Path
from typing import Literal

logger = logging.getLogger(__name__)

ImageKind = Literal["face", "sample", "snapshot"]
VALID_IMAGE_KINDS: frozenset[str] = frozenset({"face", "sample", "snapshot"})
DEFAULT_ORPHAN_GRACE_PERIOD_S = 60.0
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class InvalidImageReferenceError(ValueError):
    """Raised when an image kind or ID fails safety validation."""


class MediaStore:
    """Manages JPEG files under ``<data_dir>/images/{face,sample,snapshot}/``."""

    def __init__(self, data_dir: Path) -> None:
        self._images_root = (data_dir / "images").resolve()
        for kind in VALID_IMAGE_KINDS:
            (self._images_root / kind).mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        """Return the resolved images root directory."""
        return self._images_root

    def _resolve_target(self, kind: str, image_id: str) -> Path:
        if kind not in VALID_IMAGE_KINDS:
            raise InvalidImageReferenceError(f"Unsupported image kind: {kind!r}")
        if not _SAFE_ID_RE.match(image_id):
            raise InvalidImageReferenceError(f"Invalid image ID: {image_id!r}")
        kind_dir = (self._images_root / kind).resolve()
        target = (kind_dir / f"{image_id}.jpg").resolve()
        if not target.is_relative_to(kind_dir):
            raise InvalidImageReferenceError("Image path escapes storage directory.")
        return target

    def save_jpeg(self, kind: ImageKind, image_id: str, data: bytes) -> str:
        """Persist JPEG bytes atomically and return its relative storage path."""
        target = self._resolve_target(kind, image_id)
        tmp_path = target.with_suffix(".jpg.tmp")
        tmp_path.write_bytes(data)
        tmp_path.replace(target)
        return f"{kind}/{image_id}.jpg"

    def read_jpeg(self, kind: str, image_id: str) -> bytes | None:
        """Read JPEG bytes for a stored image, or return None if absent."""
        target = self._resolve_target(kind, image_id)
        if not target.is_file():
            return None
        return target.read_bytes()

    def read_relative(self, rel_path: str) -> bytes | None:
        """Read JPEG bytes from a previously returned relative path."""
        target = self._resolve_relative(rel_path)
        if target is None or not target.is_file():
            return None
        return target.read_bytes()

    def delete_relative(self, rel_path: str) -> bool:
        """Delete a stored file by relative path if it exists within root."""
        target = self._resolve_relative(rel_path)
        if target is None:
            return False
        try:
            target.unlink(missing_ok=True)
            return True
        except OSError:
            logger.warning("Failed to delete image file %s", rel_path, exc_info=True)
            return False

    def cleanup_orphans(
        self,
        referenced_paths: set[str],
        *,
        grace_period_s: float = DEFAULT_ORPHAN_GRACE_PERIOD_S,
        now: float | None = None,
    ) -> int:
        """Remove unreferenced ``.jpg`` files and stale ``.jpg.tmp`` files older than grace."""
        current_ts = time.time() if now is None else float(now)
        grace = max(0.0, float(grace_period_s))
        removed = 0
        for kind in VALID_IMAGE_KINDS:
            kind_dir = self._images_root / kind
            if not kind_dir.is_dir():
                continue
            for file_path in kind_dir.iterdir():
                if not file_path.is_file():
                    continue
                name = file_path.name
                is_tmp = name.endswith(".jpg.tmp")
                is_jpg = file_path.suffix == ".jpg"
                if not is_jpg and not is_tmp:
                    continue
                rel = f"{kind}/{name}"
                if is_jpg and rel in referenced_paths:
                    continue
                try:
                    mtime = file_path.stat().st_mtime
                except FileNotFoundError:
                    continue
                except OSError:
                    logger.warning("Failed to stat file %s during cleanup", rel, exc_info=True)
                    continue
                if grace > 0.0 and (current_ts - mtime) < grace:
                    continue
                try:
                    file_path.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    logger.warning("Failed to remove orphan file %s", rel, exc_info=True)
        return removed

    def _resolve_relative(self, rel_path: str) -> Path | None:
        if not rel_path:
            return None
        candidate = (self._images_root / rel_path).resolve()
        if not candidate.is_relative_to(self._images_root):
            return None
        return candidate
