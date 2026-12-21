"""Unit tests for thread-safe FaceIndex top-3 cosine matching and instant rebuild."""

from __future__ import annotations

import threading

import numpy as np
import pytest

from ha_vision_engine.vision.geometry import l2_normalize
from ha_vision_engine.vision.recognition import FaceIndex


def _vec_with_cosine(base: np.ndarray, target_cos: float, ortho: np.ndarray) -> np.ndarray:
    sin_val = float(np.sqrt(max(0.0, 1.0 - target_cos * target_cos)))
    return l2_normalize((target_cos * base + sin_val * ortho).astype(np.float32))


def test_face_index_top3_mean_cosine_and_thresholding() -> None:
    base = np.zeros(512, dtype=np.float32)
    base[0] = 1.0
    ortho = np.zeros(512, dtype=np.float32)
    ortho[1] = 1.0

    # Person A has 5 samples: cosines [0.90, 0.80, 0.70, 0.10, 0.05] -> top-3 mean = 0.80
    samples_a = [_vec_with_cosine(base, c, ortho) for c in (0.90, 0.80, 0.70, 0.10, 0.05)]
    # Person B has 2 samples (<3): cosines [0.60, 0.50] -> mean = 0.55
    samples_b = [_vec_with_cosine(base, c, ortho) for c in (0.60, 0.50)]

    index = FaceIndex(threshold=0.45)
    index.rebuild({"maxuel": samples_a, "debora": samples_b})

    assert index.person_count() == 2
    assert index.sample_count() == 7

    match = index.match(base)
    assert match.person_id == "maxuel"
    assert match.score == pytest.approx(0.80, abs=1e-4)

    # Raising threshold above 0.80 returns Match(None, best_score)
    index.set_threshold(0.85)
    unknown = index.match(base)
    assert unknown.person_id is None
    assert unknown.score == pytest.approx(0.80, abs=1e-4)

    # Rebuilding with only debora immediately updates results
    index.set_threshold(0.45)
    index.rebuild({"debora": samples_b})
    match_b = index.match(base)
    assert match_b.person_id == "debora"
    assert match_b.score == pytest.approx(0.55, abs=1e-4)

    # Empty index returns Match(None, 0.0)
    index.rebuild({})
    empty = index.match(base)
    assert empty.person_id is None
    assert empty.score == 0.0


def test_face_index_concurrent_rebuild_and_match_is_thread_safe() -> None:
    index = FaceIndex(threshold=0.45)
    rng = np.random.default_rng(123)
    emb_a = l2_normalize(rng.standard_normal(512).astype(np.float32))
    emb_b = l2_normalize(rng.standard_normal(512).astype(np.float32))
    index.rebuild({"alice": [emb_a]})

    errors: list[Exception] = []
    stop = threading.Event()

    def reader() -> None:
        try:
            while not stop.is_set():
                res = index.match(emb_a)
                assert 0.0 <= res.score <= 1.0
        except Exception as exc:
            errors.append(exc)

    def writer() -> None:
        try:
            for i in range(100):
                if i % 2 == 0:
                    index.rebuild({"alice": [emb_a], "bob": [emb_b]})
                else:
                    index.rebuild({"bob": [emb_b]})
        except Exception as exc:
            errors.append(exc)
        finally:
            stop.set()

    threads = [threading.Thread(target=reader) for _ in range(3)]
    writer_thread = threading.Thread(target=writer)
    for t in threads:
        t.start()
    writer_thread.start()
    writer_thread.join()
    for t in threads:
        t.join()

    assert errors == []
