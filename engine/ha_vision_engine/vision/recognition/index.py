"""Thread-safe in-memory cosine-similarity face index with top-3 aggregation."""

from __future__ import annotations

import threading
from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import FaceMatcher, Match
from ha_vision_engine.vision.geometry import l2_normalize


class FaceIndex(FaceMatcher):
    """In-memory face index computing per-person mean of top-K cosine similarities.

    Supports atomic instantaneous ``rebuild`` while concurrent vision worker threads
    call ``match``.
    """

    def __init__(self, threshold: float = 0.45, top_k: int = 3) -> None:
        self._lock = threading.RLock()
        self._threshold = float(threshold)
        self._top_k = max(1, int(top_k))
        # Immutable snapshot swapped atomically on rebuild: list of (person_id, matrix[N, D])
        self._entries: tuple[tuple[str, NDArray[np.float32]], ...] = ()

    @property
    def threshold(self) -> float:
        with self._lock:
            return self._threshold

    @threshold.setter
    def threshold(self, value: float) -> None:
        self.set_threshold(value)

    def set_threshold(self, threshold: float) -> None:
        """Update recognition cosine threshold atomically."""
        with self._lock:
            self._threshold = float(threshold)

    def person_count(self) -> int:
        """Return the number of persons currently indexed with at least one sample."""
        with self._lock:
            return len(self._entries)

    def sample_count(self) -> int:
        """Return total number of embeddings currently indexed."""
        with self._lock:
            return sum(int(mat.shape[0]) for _, mat in self._entries)

    def rebuild(self, samples_by_person: Mapping[str, Sequence[np.ndarray]]) -> None:
        """Atomically rebuild the entire index from ``person_id -> list[embedding]``."""
        built: list[tuple[str, NDArray[np.float32]]] = []
        for person_id, embeddings in samples_by_person.items():
            normalized: list[NDArray[np.float32]] = []
            for raw in embeddings:
                vec = l2_normalize(np.asarray(raw, dtype=np.float32))
                if vec.size > 0 and float(np.linalg.norm(vec)) > 0.0:
                    normalized.append(vec)
            if normalized:
                mat = np.stack(normalized, axis=0).astype(np.float32, copy=False)
                built.append((str(person_id), mat))
        snapshot = tuple(built)
        with self._lock:
            self._entries = snapshot

    def match(self, embedding: np.ndarray) -> Match:
        """Match ``embedding`` against all indexed persons using mean of top-3 cosines.

        Returns ``Match(person_id, best_score)`` when ``best_score >= threshold``,
        otherwise ``Match(None, best_score)`` (or ``0.0`` when the index is empty).
        """
        query = l2_normalize(np.asarray(embedding, dtype=np.float32))
        if query.size == 0 or float(np.linalg.norm(query)) <= 0.0:
            return Match(person_id=None, score=0.0)

        with self._lock:
            entries = self._entries
            threshold = self._threshold
            top_k = self._top_k

        if not entries:
            return Match(person_id=None, score=0.0)

        best_person_id: str | None = None
        best_score = -1.0

        for person_id, matrix in entries:
            if matrix.shape[1] != query.shape[0]:
                continue
            sims = matrix @ query
            if sims.size <= top_k:
                score = float(np.mean(sims))
            else:
                top_vals = np.partition(sims, sims.size - top_k)[-top_k:]
                score = float(np.mean(top_vals))
            if score > best_score:
                best_score = score
                best_person_id = person_id

        if best_person_id is None:
            return Match(person_id=None, score=0.0)

        clamped_score = max(0.0, min(1.0, float(best_score)))
        if clamped_score >= threshold:
            return Match(person_id=best_person_id, score=clamped_score)
        return Match(person_id=None, score=clamped_score)
