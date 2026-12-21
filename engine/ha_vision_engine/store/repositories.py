"""SQLite repositories for configuration, persons, samples, and review faces."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from typing import Any, cast

import numpy as np
from numpy.typing import NDArray

from .database import Database
from .models import FaceRecord, FaceStatus, PersonRecord, SampleRecord, SampleSource

_UNSET = object()


class DuplicatePersonError(ValueError):
    """Raised when attempting to create or rename a person to a duplicate name."""


def _encode_embedding(embedding: NDArray[np.float32]) -> bytes:
    arr = np.asarray(embedding, dtype=np.float32)
    return arr.tobytes()


def _decode_embedding(blob: bytes) -> NDArray[np.float32]:
    return np.frombuffer(blob, dtype=np.float32).copy()


def _decode_quality(raw_json: str) -> dict[str, Any]:
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        return {"pitch": 0.0}
    if parsed.get("pitch") is None:
        parsed["pitch"] = 0.0
    return parsed


class ConfigRepository:
    """Persists global settings and camera configurations in the ``config`` table."""

    SETTINGS_KEY = "settings"
    CAMERAS_KEY = "cameras"

    def __init__(self, db: Database) -> None:
        self._db = db

    def get_settings(self) -> dict[str, Any] | None:
        """Return saved settings dictionary or None if never persisted."""
        raw = self._get_json(self.SETTINGS_KEY)
        return raw if isinstance(raw, dict) else None

    def save_settings(self, settings: dict[str, Any]) -> None:
        """Persist global settings dictionary."""
        self._set_json(self.SETTINGS_KEY, settings)

    def get_cameras(self) -> list[dict[str, Any]]:
        """Return list of saved camera configuration dicts."""
        raw = self._get_json(self.CAMERAS_KEY)
        return raw if isinstance(raw, list) else []

    def save_cameras(self, cameras: list[dict[str, Any]]) -> None:
        """Persist the full list of camera configurations."""
        self._set_json(self.CAMERAS_KEY, cameras)

    def set_camera_enabled(self, camera_id: str, enabled: bool) -> dict[str, Any] | None:
        """Toggle ``enabled`` on a saved camera and return the updated dict, or None."""
        now = time.time()
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT value_json FROM config WHERE key = ?",
                (self.CAMERAS_KEY,),
            ).fetchone()
            cameras: list[dict[str, Any]] = json.loads(row["value_json"]) if row else []
            updated_cam: dict[str, Any] | None = None
            for cam in cameras:
                if cam.get("id") == camera_id:
                    cam["enabled"] = bool(enabled)
                    updated_cam = dict(cam)
                    break
            if updated_cam is None:
                return None
            conn.execute(
                """
                INSERT INTO config (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (self.CAMERAS_KEY, json.dumps(cameras), now),
            )
            return updated_cam

    def _get_json(self, key: str) -> Any:
        with self._db.read() as conn:
            row = conn.execute(
                "SELECT value_json FROM config WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row["value_json"])

    def _set_json(self, key: str, value: Any) -> None:
        now = time.time()
        payload = json.dumps(value)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO config (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at = excluded.updated_at
                """,
                (key, payload, now),
            )


class PersonRepository:
    """CRUD repository for enrolled persons."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list_persons(self) -> list[PersonRecord]:
        """Return all persons with their sample counts ordered by name."""
        with self._db.read() as conn:
            rows = conn.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.person_entity_id,
                    p.created_at,
                    COUNT(s.id) AS sample_count
                FROM persons p
                LEFT JOIN samples s ON s.person_id = p.id
                GROUP BY p.id
                ORDER BY p.name COLLATE NOCASE ASC
                """
            ).fetchall()
        return [self._row_to_person(r) for r in rows]

    def count(self) -> int:
        """Return total number of enrolled persons."""
        with self._db.read() as conn:
            row = conn.execute("SELECT COUNT(*) AS cnt FROM persons").fetchone()
        return int(row["cnt"]) if row else 0

    def get_person(self, person_id: str) -> PersonRecord | None:
        """Fetch a single person by ID."""
        with self._db.read() as conn:
            row = conn.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.person_entity_id,
                    p.created_at,
                    COUNT(s.id) AS sample_count
                FROM persons p
                LEFT JOIN samples s ON s.person_id = p.id
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (person_id,),
            ).fetchone()
        return self._row_to_person(row) if row else None

    def get_person_by_name(self, name: str) -> PersonRecord | None:
        """Fetch a person by case-insensitive name."""
        with self._db.read() as conn:
            row = conn.execute(
                """
                SELECT
                    p.id,
                    p.name,
                    p.person_entity_id,
                    p.created_at,
                    COUNT(s.id) AS sample_count
                FROM persons p
                LEFT JOIN samples s ON s.person_id = p.id
                WHERE p.name = ? COLLATE NOCASE
                GROUP BY p.id
                """,
                (name.strip(),),
            ).fetchone()
        return self._row_to_person(row) if row else None

    def create_person(
        self,
        name: str,
        person_entity_id: str | None = None,
    ) -> PersonRecord:
        """Create and return a new person."""
        clean_name = name.strip()
        person_id = uuid.uuid4().hex
        created_at = time.time()
        try:
            with self._db.transaction() as conn:
                conn.execute(
                    """
                    INSERT INTO persons (id, name, person_entity_id, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (person_id, clean_name, person_entity_id, created_at),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicatePersonError(f"Person {clean_name!r} already exists.") from exc
        return PersonRecord(
            id=person_id,
            name=clean_name,
            person_entity_id=person_entity_id,
            created_at=created_at,
            sample_count=0,
        )

    def update_person(
        self,
        person_id: str,
        *,
        name: str | object = _UNSET,
        person_entity_id: str | None | object = _UNSET,
    ) -> PersonRecord | None:
        """Update mutable fields on a person and return the updated record."""
        existing = self.get_person(person_id)
        if existing is None:
            return None

        new_name = existing.name if name is _UNSET else str(name).strip()
        new_entity_id = (
            existing.person_entity_id
            if person_entity_id is _UNSET
            else cast(str | None, person_entity_id)
        )

        try:
            with self._db.transaction() as conn:
                conn.execute(
                    """
                    UPDATE persons
                    SET name = ?, person_entity_id = ?
                    WHERE id = ?
                    """,
                    (new_name, new_entity_id, person_id),
                )
        except sqlite3.IntegrityError as exc:
            raise DuplicatePersonError(f"Person {new_name!r} already exists.") from exc
        return self.get_person(person_id)

    def delete_person(self, person_id: str) -> tuple[bool, list[str]]:
        """Delete a person and cascade samples. Returns ``(deleted, sample_crop_paths)``."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT id FROM persons WHERE id = ?", (person_id,)).fetchone()
            if row is None:
                return False, []
            sample_rows = conn.execute(
                "SELECT crop_path FROM samples WHERE person_id = ?",
                (person_id,),
            ).fetchall()
            crop_paths = [str(r["crop_path"]) for r in sample_rows]
            conn.execute("DELETE FROM persons WHERE id = ?", (person_id,))
        return True, crop_paths

    @staticmethod
    def _row_to_person(row: sqlite3.Row) -> PersonRecord:
        return PersonRecord(
            id=str(row["id"]),
            name=str(row["name"]),
            person_entity_id=row["person_entity_id"],
            created_at=float(row["created_at"]),
            sample_count=int(row["sample_count"]),
        )


class SampleRepository:
    """CRUD repository for enrolled face samples and embeddings."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list_by_person(self, person_id: str) -> list[SampleRecord]:
        """List all samples belonging to a person ordered newest first."""
        with self._db.read() as conn:
            rows = conn.execute(
                """
                SELECT id, person_id, source, embedding, crop_path, quality_json, created_at
                FROM samples
                WHERE person_id = ?
                ORDER BY created_at DESC
                """,
                (person_id,),
            ).fetchall()
        return [self._row_to_sample(r) for r in rows]

    def get_sample(self, sample_id: str) -> SampleRecord | None:
        """Fetch a single sample by ID."""
        with self._db.read() as conn:
            row = conn.execute(
                """
                SELECT id, person_id, source, embedding, crop_path, quality_json, created_at
                FROM samples
                WHERE id = ?
                """,
                (sample_id,),
            ).fetchone()
        return self._row_to_sample(row) if row else None

    def create_sample(
        self,
        *,
        sample_id: str,
        person_id: str,
        source: SampleSource,
        embedding: NDArray[np.float32],
        crop_path: str,
        quality: dict[str, Any],
        created_at: float | None = None,
    ) -> SampleRecord:
        """Insert and return a new face sample."""
        ts = time.time() if created_at is None else created_at
        blob = _encode_embedding(embedding)
        quality_json = json.dumps(quality)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO samples (
                    id, person_id, source, embedding, crop_path, quality_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (sample_id, person_id, source, blob, crop_path, quality_json, ts),
            )
        return SampleRecord(
            id=sample_id,
            person_id=person_id,
            source=source,
            embedding=np.asarray(embedding, dtype=np.float32).copy(),
            crop_path=crop_path,
            quality=dict(quality),
            created_at=ts,
        )

    def delete_sample(self, sample_id: str) -> SampleRecord | None:
        """Delete a sample and return the deleted record (or None if missing)."""
        with self._db.transaction() as conn:
            row = conn.execute(
                """
                SELECT id, person_id, source, embedding, crop_path, quality_json, created_at
                FROM samples
                WHERE id = ?
                """,
                (sample_id,),
            ).fetchone()
            if row is None:
                return None
            conn.execute("DELETE FROM samples WHERE id = ?", (sample_id,))
        return self._row_to_sample(row)

    def get_all_embeddings_by_person(self) -> dict[str, list[NDArray[np.float32]]]:
        """Load all enrolled embeddings grouped by ``person_id`` for FaceIndex rebuild."""
        with self._db.read() as conn:
            rows = conn.execute("SELECT person_id, embedding FROM samples").fetchall()
        grouped: dict[str, list[NDArray[np.float32]]] = {}
        for row in rows:
            pid = str(row["person_id"])
            grouped.setdefault(pid, []).append(_decode_embedding(row["embedding"]))
        return grouped

    def list_referenced_paths(self) -> set[str]:
        """Return all relative crop paths referenced by samples."""
        with self._db.read() as conn:
            rows = conn.execute("SELECT crop_path FROM samples").fetchall()
        return {str(r["crop_path"]) for r in rows if r["crop_path"]}

    @staticmethod
    def _row_to_sample(row: sqlite3.Row) -> SampleRecord:
        return SampleRecord(
            id=str(row["id"]),
            person_id=str(row["person_id"]),
            source=cast(SampleSource, row["source"]),
            embedding=_decode_embedding(row["embedding"]),
            crop_path=str(row["crop_path"]),
            quality=_decode_quality(row["quality_json"]),
            created_at=float(row["created_at"]),
        )


class FaceRepository:
    """Repository for the face review queue and retention pruning."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list_faces(
        self,
        *,
        status: str | None = "pending",
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[FaceRecord], int]:
        """Return paginated review faces and total count matching ``status``."""
        with self._db.read() as conn:
            if status and status != "all":
                total_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM faces WHERE status = ?",
                    (status,),
                ).fetchone()
                rows = conn.execute(
                    """
                    SELECT
                        f.id,
                        f.camera_id,
                        f.ts,
                        f.predicted_person_id,
                        p.name AS predicted_person_name,
                        f.confidence,
                        f.embedding,
                        f.crop_path,
                        f.snapshot_path,
                        f.quality_json,
                        f.status
                    FROM faces f
                    LEFT JOIN persons p ON p.id = f.predicted_person_id
                    WHERE f.status = ?
                    ORDER BY f.ts DESC
                    LIMIT ? OFFSET ?
                    """,
                    (status, limit, offset),
                ).fetchall()
            else:
                total_row = conn.execute("SELECT COUNT(*) AS cnt FROM faces").fetchone()
                rows = conn.execute(
                    """
                    SELECT
                        f.id,
                        f.camera_id,
                        f.ts,
                        f.predicted_person_id,
                        p.name AS predicted_person_name,
                        f.confidence,
                        f.embedding,
                        f.crop_path,
                        f.snapshot_path,
                        f.quality_json,
                        f.status
                    FROM faces f
                    LEFT JOIN persons p ON p.id = f.predicted_person_id
                    ORDER BY f.ts DESC
                    LIMIT ? OFFSET ?
                    """,
                    (limit, offset),
                ).fetchall()
        total = int(total_row["cnt"]) if total_row else 0
        return [self._row_to_face(r) for r in rows], total

    def get_face(self, face_id: str) -> FaceRecord | None:
        """Fetch a single review face by ID."""
        with self._db.read() as conn:
            row = conn.execute(
                """
                SELECT
                    f.id,
                    f.camera_id,
                    f.ts,
                    f.predicted_person_id,
                    p.name AS predicted_person_name,
                    f.confidence,
                    f.embedding,
                    f.crop_path,
                    f.snapshot_path,
                    f.quality_json,
                    f.status
                FROM faces f
                LEFT JOIN persons p ON p.id = f.predicted_person_id
                WHERE f.id = ?
                """,
                (face_id,),
            ).fetchone()
        return self._row_to_face(row) if row else None

    def create_face(
        self,
        *,
        face_id: str,
        camera_id: str,
        ts: float,
        predicted_person_id: str | None,
        confidence: float,
        embedding: NDArray[np.float32],
        crop_path: str,
        snapshot_path: str,
        quality: dict[str, Any],
        status: FaceStatus = "pending",
    ) -> FaceRecord:
        """Insert a review-queue face record."""
        blob = _encode_embedding(embedding)
        quality_json = json.dumps(quality)
        with self._db.transaction() as conn:
            conn.execute(
                """
                INSERT INTO faces (
                    id, camera_id, ts, predicted_person_id, confidence,
                    embedding, crop_path, snapshot_path, quality_json, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    face_id,
                    camera_id,
                    ts,
                    predicted_person_id,
                    float(confidence),
                    blob,
                    crop_path,
                    snapshot_path,
                    quality_json,
                    status,
                ),
            )
        created = self.get_face(face_id)
        assert created is not None
        return created

    def update_status(
        self,
        face_id: str,
        status: FaceStatus,
        *,
        predicted_person_id: str | None | object = _UNSET,
    ) -> FaceRecord | None:
        """Update status (and optionally predicted_person_id) of a review face."""
        with self._db.transaction() as conn:
            row = conn.execute("SELECT id FROM faces WHERE id = ?", (face_id,)).fetchone()
            if row is None:
                return None
            if predicted_person_id is _UNSET:
                conn.execute(
                    "UPDATE faces SET status = ? WHERE id = ?",
                    (status, face_id),
                )
            else:
                conn.execute(
                    "UPDATE faces SET status = ?, predicted_person_id = ? WHERE id = ?",
                    (status, cast(str | None, predicted_person_id), face_id),
                )
        return self.get_face(face_id)

    def delete_face(self, face_id: str) -> FaceRecord | None:
        """Delete a review face and return it, or None if not found."""
        existing = self.get_face(face_id)
        if existing is None:
            return None
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM faces WHERE id = ?", (face_id,))
        return existing

    def get_latest_by_camera(self) -> dict[str, FaceRecord]:
        """Return the most recent non-discarded face record per ``camera_id``."""
        with self._db.read() as conn:
            rows = conn.execute(
                """
                SELECT
                    f.id,
                    f.camera_id,
                    f.ts,
                    f.predicted_person_id,
                    p.name AS predicted_person_name,
                    f.confidence,
                    f.embedding,
                    f.crop_path,
                    f.snapshot_path,
                    f.quality_json,
                    f.status
                FROM faces f
                LEFT JOIN persons p ON p.id = f.predicted_person_id
                WHERE f.rowid IN (
                    SELECT rowid FROM (
                        SELECT
                            rowid,
                            ROW_NUMBER() OVER (
                                PARTITION BY camera_id ORDER BY ts DESC, rowid DESC
                            ) AS rn
                        FROM faces
                        WHERE status != 'discarded'
                    )
                    WHERE rn = 1
                )
                """
            ).fetchall()
        return {str(r["camera_id"]): self._row_to_face(r) for r in rows}

    def prune(
        self,
        *,
        retention_days: int,
        max_review_faces: int,
        now: float | None = None,
        delete_chunk_size: int = 500,
    ) -> list[str]:
        """Prune faces older than ``retention_days`` or exceeding ``max_review_faces``.

        When ``retention_days <= 0``, age-based pruning is disabled so newly captured
        pending faces are not deleted. Deletes are batched in chunks of ``delete_chunk_size``
        to stay well below SQLite's variable limit.

        Returns relative image paths (crop and snapshot) of deleted rows.
        """
        current_ts = time.time() if now is None else now
        max_keep = max(0, max_review_faces)
        chunk_size = max(1, int(delete_chunk_size))

        deleted_paths: list[str] = []
        with self._db.transaction() as conn:
            if retention_days > 0:
                cutoff_ts = current_ts - retention_days * 86400.0
                old_rows = conn.execute(
                    "SELECT id, crop_path, snapshot_path FROM faces WHERE ts < ?",
                    (cutoff_ts,),
                ).fetchall()
                if old_rows:
                    old_ids = [str(r["id"]) for r in old_rows]
                    for r in old_rows:
                        if r["crop_path"]:
                            deleted_paths.append(str(r["crop_path"]))
                        if r["snapshot_path"]:
                            deleted_paths.append(str(r["snapshot_path"]))
                    _delete_faces_by_ids(conn, old_ids, chunk_size=chunk_size)

            overflow_rows = conn.execute(
                """
                SELECT id, crop_path, snapshot_path
                FROM faces
                ORDER BY ts DESC
                LIMIT -1 OFFSET ?
                """,
                (max_keep,),
            ).fetchall()
            if overflow_rows:
                overflow_ids = [str(r["id"]) for r in overflow_rows]
                for r in overflow_rows:
                    if r["crop_path"]:
                        deleted_paths.append(str(r["crop_path"]))
                    if r["snapshot_path"]:
                        deleted_paths.append(str(r["snapshot_path"]))
                _delete_faces_by_ids(conn, overflow_ids, chunk_size=chunk_size)

        return deleted_paths

    def list_referenced_paths(self) -> set[str]:
        """Return all relative crop and snapshot paths referenced by faces."""
        with self._db.read() as conn:
            rows = conn.execute("SELECT crop_path, snapshot_path FROM faces").fetchall()
        paths: set[str] = set()
        for r in rows:
            if r["crop_path"]:
                paths.add(str(r["crop_path"]))
            if r["snapshot_path"]:
                paths.add(str(r["snapshot_path"]))
        return paths

    @staticmethod
    def _row_to_face(row: sqlite3.Row) -> FaceRecord:
        return FaceRecord(
            id=str(row["id"]),
            camera_id=str(row["camera_id"]),
            ts=float(row["ts"]),
            predicted_person_id=row["predicted_person_id"],
            predicted_person_name=row["predicted_person_name"],
            confidence=float(row["confidence"]),
            embedding=_decode_embedding(row["embedding"]),
            crop_path=str(row["crop_path"]),
            snapshot_path=str(row["snapshot_path"]),
            quality=_decode_quality(row["quality_json"]),
            status=cast(FaceStatus, row["status"]),
        )


def _delete_faces_by_ids(
    conn: sqlite3.Connection,
    face_ids: list[str],
    *,
    chunk_size: int = 500,
) -> None:
    """Batch-delete face rows by ID to avoid SQLite parameter limits."""
    for start in range(0, len(face_ids), chunk_size):
        chunk = face_ids[start : start + chunk_size]
        placeholders = ",".join("?" for _ in chunk)
        conn.execute(f"DELETE FROM faces WHERE id IN ({placeholders})", chunk)
