"""SQLite connection manager and schema initialization (WAL mode)."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS config (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS persons (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    person_entity_id TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS samples (
    id TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('camera', 'upload', 'review', 'frigate')),
    embedding BLOB NOT NULL,
    crop_path TEXT NOT NULL,
    quality_json TEXT NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_samples_person_id ON samples(person_id);

CREATE TABLE IF NOT EXISTS faces (
    id TEXT PRIMARY KEY,
    camera_id TEXT NOT NULL,
    ts REAL NOT NULL,
    predicted_person_id TEXT REFERENCES persons(id) ON DELETE SET NULL,
    confidence REAL NOT NULL,
    embedding BLOB NOT NULL,
    crop_path TEXT NOT NULL,
    snapshot_path TEXT NOT NULL,
    quality_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'assigned', 'discarded'))
);

CREATE INDEX IF NOT EXISTS idx_faces_status_ts ON faces(status, ts DESC);
CREATE INDEX IF NOT EXISTS idx_faces_ts ON faces(ts DESC);
"""


class Database:
    """Thread-safe SQLite database wrapper using WAL mode and foreign keys."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self._db_path),
            check_same_thread=False,
            timeout=30.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._initialize()

    @property
    def path(self) -> Path:
        """Return the database file path."""
        return self._db_path

    def _initialize(self) -> None:
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL;")
            self._conn.execute("PRAGMA synchronous=NORMAL;")
            self._conn.execute("PRAGMA foreign_keys=ON;")
            self._conn.executescript(SCHEMA_SQL)
            self._conn.commit()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield the SQLite connection inside a serialized transaction."""
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Yield the SQLite connection under lock for read-only queries."""
        with self._lock:
            yield self._conn

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        with self._lock:
            self._conn.close()
