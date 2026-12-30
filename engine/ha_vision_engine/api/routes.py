"""FastAPI REST and WebSocket endpoints for HA Vision Engine."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import (
    APIRouter,
    Body,
    Depends,
    FastAPI,
    File,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import JSONResponse

from ha_vision_engine.contracts import FaceValidationError, ModelsNotLoadedError
from ha_vision_engine.services import (
    BadRequestError,
    ConflictError,
    InvalidInputError,
    NotFoundError,
    RuntimeStateStore,
    ServiceUnavailableError,
    VisionService,
    WebSocketHub,
)
from ha_vision_engine.services.vision_service import MAX_UPLOAD_BYTES
from ha_vision_engine.store.media import InvalidImageReferenceError

from .auth import is_ws_authorized, verify_api_key
from .schemas import (
    AssignFaceRequestSchema,
    CameraPatchSchema,
    CaptureSampleRequestSchema,
    EngineConfigSchema,
    GazeLabelSchema,
    IdentifyRequestSchema,
    PersonCreateSchema,
    PersonUpdateSchema,
)

router = APIRouter()
_auth_router = APIRouter(dependencies=[Depends(verify_api_key)])


def _get_service(request: Request) -> VisionService:
    return request.app.state.service


def register_exception_handlers(app: FastAPI) -> None:
    """Attach domain-to-HTTP exception handlers on the FastAPI application."""

    @app.exception_handler(FaceValidationError)
    async def _handle_face_validation(_: Request, exc: FaceValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": exc.detail, "reason": exc.reason},
        )

    @app.exception_handler(NotFoundError)
    async def _handle_not_found(_: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": exc.detail},
        )

    @app.exception_handler(ConflictError)
    async def _handle_conflict(_: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": exc.detail},
        )

    @app.exception_handler(BadRequestError)
    async def _handle_bad_request(_: Request, exc: BadRequestError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": exc.detail},
        )

    @app.exception_handler(InvalidInputError)
    async def _handle_invalid_input(_: Request, exc: InvalidInputError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": exc.detail},
        )

    @app.exception_handler(InvalidImageReferenceError)
    async def _handle_invalid_image_ref(
        _: Request,
        exc: InvalidImageReferenceError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"detail": str(exc)},
        )

    @app.exception_handler(ModelsNotLoadedError)
    async def _handle_models_not_loaded(
        _: Request,
        exc: ModelsNotLoadedError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": str(exc)},
        )

    @app.exception_handler(ServiceUnavailableError)
    async def _handle_service_unavailable(
        _: Request,
        exc: ServiceUnavailableError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": exc.detail},
        )


# ----------------------------------------------------------------------
# Public Health Endpoint
# ----------------------------------------------------------------------


@router.get("/api/health")
async def get_health(service: VisionService = Depends(_get_service)) -> dict[str, Any]:
    """Return service health status (intentionally unauthenticated for probes)."""
    return service.get_health()


# ----------------------------------------------------------------------
# WebSocket Stream
# ----------------------------------------------------------------------


@router.websocket("/api/ws")
async def websocket_stream(websocket: WebSocket) -> None:
    """Push real-time camera state, person/face detections, and change events."""
    expected_key: str | None = getattr(websocket.app.state, "api_key", None)
    if not is_ws_authorized(websocket, expected_key):
        await websocket.close(code=4401)
        return

    ws_hub: WebSocketHub = websocket.app.state.ws_hub
    state_store: RuntimeStateStore = websocket.app.state.state_store
    snapshot = state_store.build_snapshot_message()
    await ws_hub.connect(websocket, snapshot)
    try:
        while True:
            await websocket.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        ws_hub.disconnect(websocket)


# ----------------------------------------------------------------------
# Config & Cameras (Authenticated)
# ----------------------------------------------------------------------


@_auth_router.get("/api/config")
async def get_config(service: VisionService = Depends(_get_service)) -> dict[str, Any]:
    """Return persisted global settings and cameras."""
    return service.get_config()


@_auth_router.put("/api/config")
async def put_config(
    payload: EngineConfigSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Persist settings and cameras and apply them live to VisionEngine."""
    return service.put_config(
        settings=payload.settings.to_contract(),
        cameras=[cam.to_contract() for cam in payload.cameras],
    )


@_auth_router.patch("/api/cameras/{camera_id}")
async def patch_camera(
    camera_id: str,
    payload: CameraPatchSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Enable or disable a camera pipeline."""
    return service.patch_camera(camera_id, enabled=payload.enabled)


@_auth_router.get("/api/cameras/{camera_id}/latest/{kind}.jpg")
async def get_latest_camera_image(
    camera_id: str,
    kind: Literal["person", "face", "snapshot"],
    service: VisionService = Depends(_get_service),
) -> Response:
    """Serve latest person snapshot, face crop, or live camera snapshot JPEG."""
    data = await service.get_latest_camera_image(camera_id, kind)
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"},
    )


@_auth_router.post("/api/cameras/{camera_id}/identify")
async def identify_camera(
    camera_id: str,
    payload: IdentifyRequestSchema | None = Body(default=None),
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Run on-demand best-shot identification on a camera."""
    duration_s = payload.duration_s if payload is not None else 3.0
    return await service.identify_camera(camera_id, duration_s=duration_s)


@_auth_router.post(
    "/api/cameras/{camera_id}/capture_sample",
    status_code=status.HTTP_201_CREATED,
)
async def capture_sample(
    camera_id: str,
    payload: CaptureSampleRequestSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Capture a single high-quality face from a camera and enroll it as a sample."""
    return await service.capture_sample(
        camera_id,
        person_id=payload.person_id,
        duration_s=payload.duration_s,
    )


@_auth_router.post(
    "/api/cameras/{camera_id}/gaze_label",
    status_code=status.HTTP_201_CREATED,
)
async def label_gaze(
    camera_id: str,
    payload: GazeLabelSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Tell whether a reported gaze was really meant for the camera."""
    return await service.label_gaze(camera_id, ts=payload.ts, intended=payload.intended)


# ----------------------------------------------------------------------
# Persons & Samples (Authenticated)
# ----------------------------------------------------------------------


@_auth_router.get("/api/persons")
async def list_persons(service: VisionService = Depends(_get_service)) -> list[dict[str, Any]]:
    """List all enrolled persons."""
    return service.list_persons()


@_auth_router.post("/api/persons", status_code=status.HTTP_201_CREATED)
async def create_person(
    payload: PersonCreateSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Create a new person."""
    return await service.create_person(
        name=payload.name,
        person_entity_id=payload.person_entity_id,
    )


@_auth_router.patch("/api/persons/{person_id}")
async def update_person(
    person_id: str,
    payload: PersonUpdateSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Update a person's name and/or linked Home Assistant entity."""
    fields = payload.model_fields_set
    return await service.update_person(
        person_id,
        has_name="name" in fields,
        name=payload.name,
        has_person_entity_id="person_entity_id" in fields,
        person_entity_id=payload.person_entity_id,
    )


@_auth_router.delete("/api/persons/{person_id}")
async def delete_person(
    person_id: str,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Delete a person, all their samples, and stored image files."""
    return await service.delete_person(person_id)


@_auth_router.get("/api/persons/{person_id}/samples")
async def list_samples(
    person_id: str,
    service: VisionService = Depends(_get_service),
) -> list[dict[str, Any]]:
    """List enrolled samples for a person."""
    return service.list_samples(person_id)


async def _read_upload_bounded(file: UploadFile, max_bytes: int) -> bytes:
    """Read an uploaded file in chunks, stopping at ``max_bytes + 1`` to prevent OOM."""
    chunks: list[bytes] = []
    total = 0
    limit = max_bytes + 1
    while total < limit:
        chunk = await file.read(min(65536, limit - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


@_auth_router.post(
    "/api/persons/{person_id}/samples",
    status_code=status.HTTP_201_CREATED,
)
async def upload_sample(
    person_id: str,
    file: UploadFile = File(...),
    source: Literal["upload", "frigate"] = Query(default="upload"),
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Upload a training photo validated by static face quality gates."""
    image_bytes = await _read_upload_bounded(file, MAX_UPLOAD_BYTES)
    return await service.upload_sample(
        person_id,
        image_bytes=image_bytes,
        source=source,
    )


@_auth_router.delete("/api/samples/{sample_id}")
async def delete_sample(
    sample_id: str,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Delete an enrolled face sample and its stored crop."""
    return await service.delete_sample(sample_id)


# ----------------------------------------------------------------------
# Review Queue (Faces) & Stored Images (Authenticated)
# ----------------------------------------------------------------------


@_auth_router.get("/api/faces")
async def list_faces(
    status_filter: Literal["pending", "assigned", "discarded", "all"] = Query(
        default="pending",
        alias="status",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """List faces in the review queue with pagination."""
    return service.list_faces(status=status_filter, limit=limit, offset=offset)


@_auth_router.post("/api/faces/{face_id}/assign")
async def assign_face(
    face_id: str,
    payload: AssignFaceRequestSchema,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Assign a review face to an existing or newly created person."""
    return await service.assign_face(
        face_id,
        person_id=payload.person_id,
        new_person_name=payload.new_person_name,
    )


@_auth_router.post("/api/faces/{face_id}/discard")
async def discard_face(
    face_id: str,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Mark a review face as discarded."""
    return await service.discard_face(face_id)


@_auth_router.delete("/api/faces/{face_id}")
async def delete_face(
    face_id: str,
    service: VisionService = Depends(_get_service),
) -> dict[str, Any]:
    """Permanently delete a review face and its stored crop/snapshot files."""
    return await service.delete_face(face_id)


@_auth_router.get("/api/images/{kind}/{image_id:path}.jpg")
async def get_stored_image(
    kind: str,
    image_id: str,
    service: VisionService = Depends(_get_service),
) -> Response:
    """Serve a stored face crop, sample crop, or snapshot JPEG safely."""
    data = service.get_stored_image(kind, image_id)
    return Response(
        content=data,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=300"},
    )


router.include_router(_auth_router)
