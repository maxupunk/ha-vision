"""Shared fixtures and fake engine client for HA Vision integration tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any, Literal
from unittest.mock import patch

from homeassistant.config_entries import ConfigSubentryData
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_vision.api import _UNSET
from custom_components.ha_vision.const import (
    CONF_API_KEY,
    CONF_CAMERA_ENTITY_ID,
    CONF_CAMERA_ID,
    CONF_DETECT_URL,
    CONF_ENABLED,
    CONF_RECORD_URL,
    CONF_SOURCE_TYPE,
    DEFAULT_PORT,
    DOMAIN,
    SOURCE_TYPE_HA_CAMERA,
    SOURCE_TYPE_RTSP,
    SUBENTRY_TYPE_CAMERA,
)
from custom_components.ha_vision.models import (
    EngineConfig,
    FaceSample,
    IdentifyResult,
    Person,
    ReviewFacesPage,
)


@pytest.fixture(autouse=True, scope="session")
def mock_bluetooth_adapters() -> None:
    """Override broken habluetooth>=10 patch in pytest-homeassistant-custom-component."""


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom_components/ha_vision in all tests."""


class FakeEngineClient:
    """In-memory fake EngineClient with deterministic WebSocket event queue."""

    def __init__(self) -> None:
        self.host = "10.0.0.200"
        self.port = DEFAULT_PORT
        self.base_url = f"http://{self.host}:{self.port}"
        self.ws_url = f"ws://{self.host}:{self.port}/api/ws"

        self.health_payload: dict[str, Any] = {
            "status": "ok",
            "version": "0.1.0",
            "device": "CPU",
            "models_loaded": True,
            "cameras_count": 1,
            "persons_count": 1,
        }
        self.health_error: Exception | None = None
        self.pushed_configs: list[EngineConfig] = []
        self.enabled_calls: list[tuple[str, bool]] = []
        self.identify_calls: list[tuple[str, float]] = []
        self.capture_calls: list[tuple[str, str, float]] = []
        self.gaze_labels: list[tuple[str, float, bool]] = []

        self.persons: list[Person] = [
            Person(
                id="p_maxuel",
                name="Maxuel",
                person_entity_id="person.maxuel",
                sample_count=3,
                created_at="2026-12-20T00:00:00Z",
            )
        ]
        self.identify_results: list[IdentifyResult] = [
            IdentifyResult(
                person_id="p_maxuel",
                person="Maxuel",
                confidence=0.92,
                known=True,
                face_id=None,
                quality={"sharpness": 120.0, "motion": 0.01},
            )
        ]
        self.camera_images: dict[tuple[str, str], bytes] = {}
        self.ws_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def health(self) -> dict[str, Any]:
        if self.health_error is not None:
            raise self.health_error
        return dict(self.health_payload)

    async def get_config(self) -> EngineConfig:
        if self.pushed_configs:
            return self.pushed_configs[-1]
        return EngineConfig()

    async def put_config(self, payload: EngineConfig | dict[str, Any]) -> EngineConfig:
        cfg = payload if isinstance(payload, EngineConfig) else EngineConfig.from_dict(payload)
        self.pushed_configs.append(cfg)
        return cfg

    async def set_camera_enabled(self, camera_id: str, enabled: bool) -> dict[str, Any]:
        self.enabled_calls.append((camera_id, enabled))
        return {"id": camera_id, "enabled": enabled}

    async def identify(self, camera_id: str, duration_s: float = 3.0) -> list[IdentifyResult]:
        self.identify_calls.append((camera_id, duration_s))
        return list(self.identify_results)

    async def label_gaze(self, camera_id: str, ts: float, intended: bool) -> None:
        self.gaze_labels.append((camera_id, ts, intended))

    async def capture_sample(
        self,
        camera_id: str,
        person_id: str,
        duration_s: float = 3.0,
    ) -> FaceSample:
        self.capture_calls.append((camera_id, person_id, duration_s))
        return FaceSample(
            id="s_captured_1",
            person_id=person_id,
            source="camera",
            quality={"sharpness": 115.0, "size": 120},
            created_at="2026-12-20T12:00:00Z",
            image_url="/api/images/sample/s_captured_1.jpg",
        )

    async def get_camera_image(
        self,
        camera_id: str,
        kind: Literal["person", "face", "snapshot"],
    ) -> bytes | None:
        return self.camera_images.get((camera_id, kind))

    async def list_persons(self) -> list[Person]:
        return list(self.persons)

    async def create_person(self, name: str, person_entity_id: str | None = None) -> Person:
        person = Person(id=f"p_{name.lower()}", name=name, person_entity_id=person_entity_id)
        self.persons.append(person)
        return person

    async def update_person(
        self,
        person_id: str,
        *,
        name: str | object = _UNSET,
        person_entity_id: str | None | object = _UNSET,
    ) -> Person:
        for person in self.persons:
            if person.id == person_id:
                if name is not _UNSET:
                    person.name = str(name)
                if person_entity_id is not _UNSET:
                    person.person_entity_id = (
                        str(person_entity_id) if person_entity_id is not None else None
                    )
                return person
        raise KeyError(person_id)

    async def delete_person(self, person_id: str) -> None:
        self.persons = [p for p in self.persons if p.id != person_id]

    async def list_samples(self, person_id: str) -> list[FaceSample]:
        return []

    async def upload_sample(
        self,
        person_id: str,
        data: bytes,
        filename: str,
        content_type: str = "image/jpeg",
    ) -> FaceSample:
        return FaceSample(id="s_up_1", person_id=person_id, source="upload")

    async def delete_sample(self, sample_id: str) -> None:
        return None

    async def list_faces(
        self,
        status: str = "pending",
        limit: int = 50,
        offset: int = 0,
    ) -> ReviewFacesPage:
        return ReviewFacesPage(items=[], total=0)

    async def assign_face(
        self,
        face_id: str,
        *,
        person_id: str | None = None,
        new_person_name: str | None = None,
    ) -> dict[str, Any]:
        return {"status": "assigned"}

    async def discard_face(self, face_id: str) -> dict[str, Any]:
        return {"status": "discarded"}

    async def delete_face(self, face_id: str) -> None:
        return None

    async def get_image(
        self,
        kind: Literal["face", "sample", "snapshot"],
        image_id: str,
    ) -> bytes | None:
        return None

    async def ws_messages(self) -> AsyncIterator[dict[str, Any]]:
        while True:
            msg = await self.ws_queue.get()
            if msg is None:
                return
            yield msg


def make_rtsp_camera_subentry(
    name: str = "Laboratorio",
    camera_id: str = "laboratorio",
    detect_url: str = "rtsp://admin:secret@10.0.0.10:554/cam4_sub",
    record_url: str | None = "rtsp://admin:secret@10.0.0.10:554/cam4_main",
) -> ConfigSubentryData:
    """Create a ConfigSubentryData dict for an RTSP camera."""
    return {
        "subentry_type": SUBENTRY_TYPE_CAMERA,
        "title": name,
        "unique_id": camera_id,
        "data": {
            CONF_CAMERA_ID: camera_id,
            CONF_NAME: name,
            CONF_SOURCE_TYPE: SOURCE_TYPE_RTSP,
            CONF_DETECT_URL: detect_url,
            CONF_RECORD_URL: record_url,
            CONF_ENABLED: True,
        },
    }


def make_ha_camera_subentry(
    name: str = "Campainha Casa",
    camera_id: str = "campainha_casa",
    entity_id: str = "camera.campainha_casa",
) -> ConfigSubentryData:
    """Create a ConfigSubentryData dict for an HA camera entity."""
    return {
        "subentry_type": SUBENTRY_TYPE_CAMERA,
        "title": name,
        "unique_id": camera_id,
        "data": {
            CONF_CAMERA_ID: camera_id,
            CONF_NAME: name,
            CONF_SOURCE_TYPE: SOURCE_TYPE_HA_CAMERA,
            CONF_CAMERA_ENTITY_ID: entity_id,
            CONF_ENABLED: True,
        },
    }


def create_mock_entry(
    subentries: list[ConfigSubentryData] | None = None,
    *,
    api_key: str = "super-secret-api-key",
    options: dict[str, Any] | None = None,
) -> MockConfigEntry:
    """Build a MockConfigEntry for HA Vision."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="HA Vision (10.0.0.200:8765)",
        unique_id="10.0.0.200:8765",
        data={
            CONF_HOST: "10.0.0.200",
            CONF_PORT: DEFAULT_PORT,
            CONF_API_KEY: api_key,
        },
        options=options or {},
        subentries_data=subentries if subentries is not None else [make_rtsp_camera_subentry()],
    )


async def setup_integration(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    fake_client: FakeEngineClient,
) -> MockConfigEntry:
    """Set up HA Vision entry with a patched FakeEngineClient and initial WS snapshot."""
    entry.add_to_hass(hass)
    with (
        patch("custom_components.ha_vision.EngineClient", return_value=fake_client),
        patch("custom_components.ha_vision.panel.async_setup_panel"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry
