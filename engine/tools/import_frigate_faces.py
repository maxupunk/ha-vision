#!/usr/bin/env python3
"""Import Frigate trained face photos into HA Vision Engine through quality gates.

Scans ``<frigate-faces-dir>/<person_name>/*.{webp,jpg,jpeg,png}``, converts each image
to JPEG when necessary, ensures the person exists in the engine, and uploads each photo
via ``POST /api/persons/{id}/samples?source=frigate``.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import httpx
import numpy as np

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset({".webp", ".jpg", ".jpeg", ".png"})


@dataclass
class PersonImportStats:
    """Import counters for a single person folder."""

    name: str
    imported: int = 0
    rejected: int = 0
    reasons: Counter[str] = field(default_factory=Counter)


@dataclass
class ImportSummary:
    """Aggregated summary across all imported persons."""

    persons: list[PersonImportStats] = field(default_factory=list)

    @property
    def total_imported(self) -> int:
        return sum(p.imported for p in self.persons)

    @property
    def total_rejected(self) -> int:
        return sum(p.rejected for p in self.persons)

    @property
    def total_reasons(self) -> Counter[str]:
        combined: Counter[str] = Counter()
        for p in self.persons:
            combined.update(p.reasons)
        return combined


def load_as_jpeg(image_path: Path, *, quality: int = 95) -> bytes | None:
    """Load an image file (webp/jpg/jpeg/png) and return valid JPEG bytes, or None."""
    try:
        raw = image_path.read_bytes()
    except OSError:
        return None
    if not raw:
        return None

    arr = np.frombuffer(raw, dtype=np.uint8)
    decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if decoded is None:
        return None

    # Keep original bytes if already a decodable JPEG to avoid unnecessary recompression.
    if image_path.suffix.lower() in {".jpg", ".jpeg"}:
        return raw

    ok, encoded = cv2.imencode(".jpg", decoded, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        return None
    return encoded.tobytes()


def _discover_person_images(root_dir: Path) -> list[tuple[str, list[Path]]]:
    """Discover ``(person_name, sorted_image_paths)`` pairs in ``root_dir``."""
    discovered: list[tuple[str, list[Path]]] = []
    for entry in sorted(root_dir.iterdir(), key=lambda p: p.name.lower()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        files = sorted(
            (
                f
                for f in entry.iterdir()
                if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
            ),
            key=lambda p: p.name.lower(),
        )
        if files:
            discovered.append((entry.name, files))
    return discovered


def _ensure_person(
    client: httpx.Client,
    persons_by_lower_name: dict[str, str],
    person_name: str,
) -> str:
    """Return existing person ID or create a new person via the Engine REST API."""
    key = person_name.strip().lower()
    if key in persons_by_lower_name:
        return persons_by_lower_name[key]
    resp = client.post("/api/persons", json={"name": person_name.strip()})
    resp.raise_for_status()
    created = resp.json()
    person_id = str(created["id"])
    persons_by_lower_name[key] = person_id
    return person_id


def import_frigate_faces(
    *,
    frigate_faces_dir: Path,
    engine_url: str,
    api_key: str | None = None,
    timeout: float = 30.0,
    dry_run: bool = False,
    client: httpx.Client | None = None,
) -> ImportSummary:
    """Scan ``frigate_faces_dir`` and upload each face photo to the HA Vision Engine."""
    if not frigate_faces_dir.is_dir():
        raise FileNotFoundError(f"Frigate faces directory not found: {frigate_faces_dir}")

    headers: dict[str, str] = {}
    if api_key:
        headers["X-Api-Key"] = api_key

    owns_client = client is None
    http_client = client or httpx.Client(
        base_url=engine_url.rstrip("/"),
        headers=headers,
        timeout=timeout,
    )

    summary = ImportSummary()
    try:
        discovered = _discover_person_images(frigate_faces_dir)
        persons_by_name: dict[str, str] = {}

        if not dry_run:
            resp = http_client.get("/api/persons")
            resp.raise_for_status()
            for person in resp.json():
                persons_by_name[str(person["name"]).strip().lower()] = str(person["id"])

        for person_name, image_paths in discovered:
            stats = PersonImportStats(name=person_name)
            summary.persons.append(stats)

            person_id = (
                "dry-run"
                if dry_run
                else _ensure_person(http_client, persons_by_name, person_name)
            )

            for img_path in image_paths:
                jpeg_bytes = load_as_jpeg(img_path)
                if jpeg_bytes is None:
                    stats.rejected += 1
                    stats.reasons["invalid_image"] += 1
                    continue

                if dry_run:
                    stats.imported += 1
                    continue

                filename = f"{img_path.stem}.jpg"
                try:
                    upload_resp = http_client.post(
                        f"/api/persons/{person_id}/samples",
                        params={"source": "frigate"},
                        files={"file": (filename, jpeg_bytes, "image/jpeg")},
                    )
                except httpx.HTTPError:
                    stats.rejected += 1
                    stats.reasons["http_error"] += 1
                    continue
                if upload_resp.status_code in (200, 201):
                    stats.imported += 1
                elif upload_resp.status_code == 422:
                    stats.rejected += 1
                    try:
                        body = upload_resp.json()
                        reason = str(body.get("reason") or "validation_error")
                    except ValueError:
                        reason = "validation_error"
                    stats.reasons[reason] += 1
                else:
                    stats.rejected += 1
                    stats.reasons[f"http_{upload_resp.status_code}"] += 1
    finally:
        if owns_client:
            http_client.close()

    return summary


def format_summary(summary: ImportSummary) -> str:
    """Format a human-readable import report."""
    lines = ["=== HA Vision — Frigate Face Import Summary ==="]
    if not summary.persons:
        lines.append("No person folders with supported images found.")
        return "\n".join(lines)

    for p in summary.persons:
        reason_str = ""
        if p.reasons:
            details = ", ".join(f"{k}={v}" for k, v in sorted(p.reasons.items()))
            reason_str = f" ({details})"
        lines.append(f"- {p.name}: imported={p.imported}, rejected={p.rejected}{reason_str}")

    lines.append(
        f"Total: imported={summary.total_imported}, rejected={summary.total_rejected}"
    )
    if summary.total_reasons:
        breakdown = ", ".join(f"{k}={v}" for k, v in sorted(summary.total_reasons.items()))
        lines.append(f"Rejection reasons: {breakdown}")
    return "\n".join(lines)


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Import face photos from Frigate's clips/faces directory into HA Vision Engine."
        ),
    )
    parser.add_argument(
        "--frigate-faces-dir",
        type=Path,
        required=True,
        help="Path to Frigate faces directory containing <person_name>/*.{webp,jpg,jpeg,png}",
    )
    parser.add_argument(
        "--engine-url",
        type=str,
        required=True,
        help="Base URL of HA Vision Engine (e.g. http://10.0.0.200:8765)",
    )
    parser.add_argument(
        "--api-key",
        type=str,
        default=os.getenv("HA_VISION_API_KEY"),
        help="Optional API key (defaults to HA_VISION_API_KEY env var)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="HTTP request timeout in seconds (default: 30)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and convert images without calling the engine API",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    args = _parse_args(argv)
    try:
        summary = import_frigate_faces(
            frigate_faces_dir=args.frigate_faces_dir,
            engine_url=args.engine_url,
            api_key=args.api_key,
            timeout=args.timeout,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(format_summary(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
