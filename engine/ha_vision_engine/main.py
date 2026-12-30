"""FastAPI application factory and lifespan management for HA Vision Engine."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI

from ha_vision_engine import __version__
from ha_vision_engine.api import register_exception_handlers, router
from ha_vision_engine.contracts import (
    FaceMatcher,
    VisionEngineProtocol,
    VisionEvents,
    VisionSettings,
)
from ha_vision_engine.services import (
    EngineEventBridge,
    FaceIndexProtocol,
    FaceObservationRecorder,
    GazeSampleStore,
    RuntimeStateStore,
    VisionService,
    WebSocketHub,
    configure_logging,
)
from ha_vision_engine.store import (
    ConfigRepository,
    Database,
    FaceRepository,
    MediaStore,
    PersonRepository,
    SampleRepository,
)

logger = logging.getLogger(__name__)

EngineFactory = Callable[[VisionSettings, VisionEvents, FaceMatcher], VisionEngineProtocol]


@dataclass(frozen=True)
class EngineRuntimeOptions:
    """Environment-driven runtime configuration for the FastAPI engine."""

    data_dir: Path
    models_dir: Path
    api_key: str | None
    device: str
    hwaccel: str
    retention_interval_s: float

    @classmethod
    def from_env(cls) -> EngineRuntimeOptions:
        """Load runtime options from ``HA_VISION_*`` environment variables."""
        api_key = (os.getenv("HA_VISION_API_KEY") or "").strip() or None
        interval_raw = os.getenv("HA_VISION_RETENTION_INTERVAL_S", "3600")
        try:
            retention_interval_s = max(5.0, float(interval_raw))
        except ValueError:
            retention_interval_s = 3600.0
        return cls(
            data_dir=Path(os.getenv("HA_VISION_DATA_DIR", "/data")),
            models_dir=Path(os.getenv("HA_VISION_MODELS_DIR", "/app/models")),
            api_key=api_key,
            device=os.getenv("HA_VISION_DEVICE", "AUTO"),
            hwaccel=os.getenv("HA_VISION_HWACCEL", "none"),
            retention_interval_s=retention_interval_s,
        )


def _build_default_face_index(threshold: float) -> FaceIndexProtocol:
    from ha_vision_engine.vision import FaceIndex

    return FaceIndex(threshold=threshold)


def _build_default_engine_factory(models_dir: Path) -> EngineFactory:
    def _factory(
        settings: VisionSettings,
        events: VisionEvents,
        matcher: FaceMatcher,
    ) -> VisionEngineProtocol:
        from ha_vision_engine.vision import VisionEngine

        return VisionEngine(
            settings=settings,
            events=events,
            matcher=matcher,
            models_dir=models_dir,
        )

    return _factory


async def _retention_loop(service: VisionService, interval_s: float) -> None:
    """Periodically prune expired review faces and orphaned image files."""
    while True:
        try:
            await asyncio.sleep(interval_s)
            stats = await asyncio.to_thread(service.run_retention_once)
            if stats["pruned_files"] or stats["orphans_removed"]:
                logger.info(
                    "Retention cleanup removed %d pruned files and %d orphan files.",
                    stats["pruned_files"],
                    stats["orphans_removed"],
                )
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Error during periodic retention cleanup.")


def create_app(
    *,
    data_dir: Path | None = None,
    models_dir: Path | None = None,
    api_key: str | None = None,
    retention_interval_s: float | None = None,
    engine_factory: EngineFactory | None = None,
    face_index: FaceIndexProtocol | None = None,
) -> FastAPI:
    """Construct the FastAPI application with wired storage, services, and VisionEngine."""
    configure_logging()
    with contextlib.suppress(Exception):
        import cv2

        cv2.setNumThreads(1)
    env_opts = EngineRuntimeOptions.from_env()

    resolved_data_dir = data_dir if data_dir is not None else env_opts.data_dir
    resolved_models_dir = models_dir if models_dir is not None else env_opts.models_dir
    resolved_api_key = (
        api_key.strip() or None
        if api_key is not None
        else env_opts.api_key
    )
    resolved_retention_s = (
        retention_interval_s
        if retention_interval_s is not None
        else env_opts.retention_interval_s
    )

    default_settings = VisionSettings(
        device=env_opts.device,
        hwaccel=env_opts.hwaccel,
    )

    db = Database(resolved_data_dir / "ha_vision.db")
    media = MediaStore(resolved_data_dir)
    config_repo = ConfigRepository(db)
    person_repo = PersonRepository(db)
    sample_repo = SampleRepository(db)
    face_repo = FaceRepository(db)

    state_store = RuntimeStateStore()
    ws_hub = WebSocketHub()
    gaze_samples = GazeSampleStore(resolved_data_dir)

    resolved_index = (
        face_index
        if face_index is not None
        else _build_default_face_index(default_settings.recognition_threshold)
    )

    # Late-bound settings provider so the event bridge always reads live settings.
    service_holder: dict[str, VisionService] = {}

    def _get_live_settings() -> VisionSettings:
        svc = service_holder.get("service")
        return svc.get_current_settings() if svc is not None else default_settings

    face_recorder = FaceObservationRecorder(
        persons=person_repo,
        faces=face_repo,
        media=media,
        state_store=state_store,
    )

    event_bridge = EngineEventBridge(
        state_store=state_store,
        ws_hub=ws_hub,
        persons=person_repo,
        faces=face_repo,
        media=media,
        get_settings=_get_live_settings,
        gaze_samples=gaze_samples,
        face_recorder=face_recorder,
    )

    factory = engine_factory or _build_default_engine_factory(resolved_models_dir)
    engine = factory(default_settings, event_bridge, resolved_index)

    service = VisionService(
        config_repo=config_repo,
        person_repo=person_repo,
        sample_repo=sample_repo,
        face_repo=face_repo,
        media=media,
        state_store=state_store,
        ws_hub=ws_hub,
        face_index=resolved_index,
        engine=engine,
        gaze_samples=gaze_samples,
        default_settings=default_settings,
        face_recorder=face_recorder,
    )
    service_holder["service"] = service

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        ws_hub.attach_loop(asyncio.get_running_loop())
        service.initialize()
        retention_task: asyncio.Task[None] | None = None
        if resolved_retention_s > 0:
            retention_task = asyncio.create_task(_retention_loop(service, resolved_retention_s))
        try:
            yield
        finally:
            if retention_task is not None:
                retention_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await retention_task
            await ws_hub.close_all()
            try:
                engine.stop()
            finally:
                db.close()

    app = FastAPI(
        title="HA Vision Engine",
        version=__version__,
        lifespan=lifespan,
    )
    app.state.api_key = resolved_api_key
    app.state.db = db
    app.state.media = media
    app.state.state_store = state_store
    app.state.ws_hub = ws_hub
    app.state.face_index = resolved_index
    app.state.event_bridge = event_bridge
    app.state.engine = engine
    app.state.service = service

    register_exception_handlers(app)
    app.include_router(router)
    return app
