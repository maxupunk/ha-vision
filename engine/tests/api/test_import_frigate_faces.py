"""Tests for tools/import_frigate_faces.py CLI and image conversion."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ha_vision_engine.vision.recognition.index import FaceIndex
from tests.conftest import FakeVisionEngine, make_quality, make_shot

_TOOL_PATH = Path(__file__).resolve().parents[2] / "tools" / "import_frigate_faces.py"
_SPEC = importlib.util.spec_from_file_location("import_frigate_faces", _TOOL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_TOOL = importlib.util.module_from_spec(_SPEC)
sys.modules["import_frigate_faces"] = _TOOL
_SPEC.loader.exec_module(_TOOL)


def _write_image(path: Path, ext: str, color: tuple[int, int, int]) -> None:
    img = np.zeros((120, 120, 3), dtype=np.uint8)
    img[:, :] = color
    ok, buf = cv2.imencode(ext, img)
    assert ok
    path.write_bytes(buf.tobytes())


def test_import_frigate_faces_converts_formats_and_reports_rejections(
    api_env: tuple[TestClient, FakeVisionEngine, FaceIndex, FastAPI],
    tmp_path: Path,
) -> None:
    client, engine, _, _ = api_env

    # Pre-create Maxuel so importer reuses existing person (case-insensitive)
    client.post("/api/persons", json={"name": "Maxuel"})

    faces_dir = tmp_path / "frigate_faces"
    (faces_dir / "maxuel").mkdir(parents=True)
    (faces_dir / "Debora").mkdir(parents=True)

    # Good webp + good png + corrupted jpg + blurry jpg
    _write_image(faces_dir / "maxuel" / "01_good.webp", ".webp", (10, 200, 10))
    _write_image(faces_dir / "maxuel" / "02_blurry.jpg", ".jpg", (200, 10, 10))
    (faces_dir / "maxuel" / "03_corrupt.jpg").write_bytes(b"not-an-image")
    _write_image(faces_dir / "Debora" / "01_good.png", ".png", (10, 10, 200))

    # Inspect uploaded JPEG bytes to decide pass vs blurry
    def _analyze(jpeg: bytes):
        arr = np.frombuffer(jpeg, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        assert img is not None
        # Red-channel dominant image -> reject as blurry (BGR: B=200 for 02_blurry)
        b_mean = float(img[:, :, 0].mean())
        if b_mean > 150:
            return [
                make_shot(
                    camera_id="upload",
                    seed=99,
                    quality=make_quality(passed=False, reasons=("blurry",), sharpness=12.0),
                )
            ]
        return [make_shot(camera_id="upload", seed=98)]

    engine.analyze_handler = _analyze

    summary = _TOOL.import_frigate_faces(
        frigate_faces_dir=faces_dir,
        engine_url="http://testserver",
        client=client,
    )

    assert summary.total_imported == 2
    assert summary.total_rejected == 2
    assert summary.total_reasons["blurry"] == 1
    assert summary.total_reasons["invalid_image"] == 1

    report = _TOOL.format_summary(summary)
    assert "imported=2, rejected=2" in report
    assert "blurry=1" in report
    assert "invalid_image=1" in report

    # Verify persons and frigate sample source in engine DB
    persons = {p["name"]: p for p in client.get("/api/persons").json()}
    assert set(persons.keys()) == {"Maxuel", "Debora"}
    assert persons["Maxuel"]["sample_count"] == 1
    assert persons["Debora"]["sample_count"] == 1

    maxuel_samples = client.get(f"/api/persons/{persons['Maxuel']['id']}/samples").json()
    assert maxuel_samples[0]["source"] == "frigate"


def test_import_frigate_faces_dry_run(tmp_path: Path) -> None:
    faces_dir = tmp_path / "dry"
    (faces_dir / "Dominik").mkdir(parents=True)
    _write_image(faces_dir / "Dominik" / "face.webp", ".webp", (100, 150, 200))
    (faces_dir / "Dominik" / "broken.png").write_bytes(b"corrupt")

    summary = _TOOL.import_frigate_faces(
        frigate_faces_dir=faces_dir,
        engine_url="http://127.0.0.1:9",  # never called in dry_run
        dry_run=True,
    )
    assert summary.total_imported == 1
    assert summary.total_rejected == 1
    assert summary.total_reasons["invalid_image"] == 1


def test_import_frigate_faces_continues_after_per_file_http_error(tmp_path: Path) -> None:
    import httpx

    faces_dir = tmp_path / "frigate_err"
    (faces_dir / "Alice").mkdir(parents=True)
    _write_image(faces_dir / "Alice" / "01_timeout.jpg", ".jpg", (10, 200, 10))
    _write_image(faces_dir / "Alice" / "02_ok.jpg", ".jpg", (10, 200, 10))

    post_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_count
        if request.method == "GET" and request.url.path == "/api/persons":
            return httpx.Response(200, json=[{"id": "p1", "name": "Alice"}])
        if request.method == "POST" and request.url.path == "/api/persons/p1/samples":
            post_count += 1
            if post_count == 1:
                raise httpx.ReadTimeout("simulated timeout", request=request)
            return httpx.Response(201, json={"id": "s1"})
        return httpx.Response(404)

    with httpx.Client(base_url="http://testserver", transport=httpx.MockTransport(handler)) as cli:
        summary = _TOOL.import_frigate_faces(
            frigate_faces_dir=faces_dir,
            engine_url="http://testserver",
            client=cli,
        )

    assert summary.total_imported == 1
    assert summary.total_rejected == 1
    assert summary.total_reasons["http_error"] == 1
