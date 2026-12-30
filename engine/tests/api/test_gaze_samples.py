"""Storage of labelled gazes."""

from __future__ import annotations

import json
from pathlib import Path

from ha_vision_engine.services import GazeSampleStore
from tests.conftest import make_quality, make_shot


def test_saves_labelled_gazes_and_keeps_only_the_newest(tmp_path: Path) -> None:
    store = GazeSampleStore(tmp_path, max_samples=2)
    quality = make_quality(yaw=0.1)
    shots = [make_shot(camera_id="lab", ts=ts, quality=quality) for ts in (1.0, 2.0, 3.0)]
    for shot in shots:
        store.remember(shot)
    assert not (tmp_path / "gaze").exists()

    for shot in shots:
        assert store.label("lab", shot.ts, intended=False) == "unintended"
    folder = tmp_path / "gaze" / "unintended"
    names = ["lab-2000.jpg", "lab-2000.json", "lab-3000.jpg", "lab-3000.json"]
    assert sorted(path.name for path in folder.iterdir()) == names
    assert (folder / "lab-3000.jpg").read_bytes() == shots[2].snapshot_jpeg
    saved = json.loads((folder / "lab-3000.json").read_text(encoding="utf-8"))
    assert saved["intended"] is False
    assert saved["quality"]["yaw"] == 0.1

    store.remember(make_shot(camera_id="lab", ts=4.0))
    assert store.label("lab", 4.0, intended=True) == "intended"
