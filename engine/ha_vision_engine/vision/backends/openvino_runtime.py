"""OpenVINO Runtime ONNX model wrapper and model path resolution."""

from __future__ import annotations

import logging
import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

logger = logging.getLogger(__name__)


def select_target_device(requested_device: str, available_devices: Sequence[str]) -> str:
    """Resolve OpenVINO target device, preferring direct GPU over AUTO to avoid dual-compiling.

    OpenVINO ``AUTO`` compiles and retains graphs on both CPU and GPU concurrently,
    roughly doubling RSS and thread count. When ``AUTO`` is requested and an Intel GPU
    is available, targeting ``GPU`` directly keeps weights single-resident in FP16
    while preserving explicit CPU fallback on compilation error.
    """
    req = (requested_device or "AUTO").strip() or "AUTO"
    if req.upper() != "AUTO":
        return req
    for dev in available_devices:
        name = str(dev).strip()
        if name.upper() == "GPU" or name.upper().startswith("GPU."):
            return "GPU"
    return "CPU"


def resolve_cache_dir(cache_dir: str | Path | None = None) -> Path | None:
    """Resolve writable OpenVINO compiled-model cache directory, or None if disabled/unavailable."""
    if cache_dir is not None:
        candidate = Path(cache_dir)
    else:
        raw_override = os.environ.get("HA_VISION_OV_CACHE_DIR")
        if raw_override is not None:
            cleaned = raw_override.strip()
            if not cleaned or cleaned.lower() in ("none", "off", "false", "0"):
                return None
            candidate = Path(cleaned)
        else:
            data_dir = Path(os.environ.get("HA_VISION_DATA_DIR", "/data"))
            if not data_dir.exists():
                return None
            candidate = data_dir / "ov_cache"
    try:
        candidate.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.debug("OpenVINO cache dir %s unavailable (%s); caching disabled", candidate, exc)
        return None
    return candidate


def build_compile_config(
    target_device: str,
    *,
    cache_dir: Path | None = None,
    cpu_count: int | None = None,
) -> dict[str, str]:
    """Build low-overhead OpenVINO compile properties tuned for serialized single-stream latency."""
    config: dict[str, str] = {
        "PERFORMANCE_HINT": "LATENCY",
        "NUM_STREAMS": "1",
    }
    upper = target_device.upper()
    if upper == "GPU" or upper.startswith("GPU."):
        config["INFERENCE_PRECISION_HINT"] = "f16"
    elif upper == "CPU":
        cores = cpu_count if cpu_count is not None else (os.cpu_count() or 2)
        config["INFERENCE_NUM_THREADS"] = str(min(4, max(1, int(cores))))
    if cache_dir is not None:
        config["CACHE_DIR"] = str(cache_dir)
    return config


@dataclass(frozen=True)
class ModelPaths:
    """Resolved filesystem paths to the ONNX models."""

    person_model: Path
    face_det_model: Path
    face_rec_model: Path


def _pick_first_existing(base_dir: Path, candidates: tuple[str, ...]) -> Path:
    for name in candidates:
        candidate = Path(name)
        path = candidate if candidate.is_absolute() else base_dir / candidate
        if path.is_file():
            return path
    first = Path(candidates[0])
    return first if first.is_absolute() else base_dir / first


def resolve_model_paths(models_dir: str | Path | None = None) -> ModelPaths:
    """Resolve ONNX model file paths from explicit dir, env vars, and buffalo_l/s fallbacks."""
    env_dir = os.environ.get("HA_VISION_MODELS_DIR")
    if models_dir is not None:
        base_dir = Path(models_dir)
    elif env_dir:
        base_dir = Path(env_dir)
    elif Path("/app/models").is_dir():
        base_dir = Path("/app/models")
    else:
        base_dir = Path("models")

    person_override = os.environ.get("HA_VISION_PERSON_MODEL")
    face_det_override = os.environ.get("HA_VISION_FACE_DET_MODEL")
    face_rec_override = os.environ.get("HA_VISION_FACE_REC_MODEL")

    person_candidates = (person_override,) if person_override else ("yolo11n.onnx",)
    face_det_candidates = (
        (face_det_override,) if face_det_override else ("det_10g.onnx", "det_500m.onnx")
    )
    face_rec_candidates = (
        (face_rec_override,) if face_rec_override else ("w600k_r50.onnx", "w600k_mbf.onnx")
    )

    return ModelPaths(
        person_model=_pick_first_existing(base_dir, person_candidates),
        face_det_model=_pick_first_existing(base_dir, face_det_candidates),
        face_rec_model=_pick_first_existing(base_dir, face_rec_candidates),
    )


def _resolve_execution_device(compiled: Any, *, fallback: str) -> str:
    """Query actual OpenVINO ``EXECUTION_DEVICES`` from a compiled model."""
    try:
        devices = compiled.get_property("EXECUTION_DEVICES")
    except Exception:
        return fallback
    if isinstance(devices, str):
        cleaned = devices.strip()
        return cleaned or fallback
    if isinstance(devices, (list, tuple)):
        parts = [str(d).strip() for d in devices if str(d).strip()]
        if parts:
            return ",".join(parts)
    return fallback


class OpenVINOModel:
    """Compiles and executes an ONNX model via OpenVINO Runtime with CPU fallback."""

    def __init__(
        self,
        model_path: Path,
        *,
        device: str = "AUTO",
        fixed_input_shape: tuple[int, ...] | None = None,
        core: Any | None = None,
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"ONNX model not found: {model_path}")

        import openvino as ov

        self._model_path = model_path
        self._core = core if core is not None else ov.Core()
        model = self._core.read_model(str(model_path))

        if fixed_input_shape is not None:
            try:
                model.reshape(ov.PartialShape(list(fixed_input_shape)))
            except Exception as exc:
                logger.debug(
                    "Could not reshape %s to %s (%s); keeping original shape",
                    model_path.name,
                    fixed_input_shape,
                    exc,
                )

        requested_device = (device or "AUTO").strip() or "AUTO"
        available = list(getattr(self._core, "available_devices", []) or [])
        target_device = select_target_device(requested_device, available)
        cache_dir = resolve_cache_dir()
        fallback_device = target_device

        def _compile(dev: str) -> Any:
            cfg = build_compile_config(dev, cache_dir=cache_dir)
            try:
                return self._core.compile_model(model, dev, cfg)
            except TypeError:
                return self._core.compile_model(model, dev)
            except Exception as cfg_exc:
                if not cfg:
                    raise
                logger.debug(
                    "OpenVINO compile_model(%s, %s) with config %s failed (%s); retrying defaults",
                    model_path.name,
                    dev,
                    cfg,
                    cfg_exc,
                )
                return self._core.compile_model(model, dev)

        try:
            compiled = _compile(target_device)
        except Exception as exc:
            if target_device.upper() == "CPU":
                raise
            logger.warning(
                "Failed to compile %s on device '%s' (%s); falling back to CPU",
                model_path.name,
                target_device,
                exc,
            )
            fallback_device = "CPU"
            compiled = _compile("CPU")

        resolved_device = _resolve_execution_device(compiled, fallback=fallback_device)
        self._compiled = compiled
        self._infer_request = compiled.create_infer_request()
        self._resolved_device = resolved_device
        self._num_outputs = len(compiled.outputs)
        logger.info(
            "Loaded ONNX model %s on OpenVINO device %s (requested=%s, target=%s)",
            model_path.name,
            resolved_device,
            requested_device,
            target_device,
        )

    @property
    def resolved_device(self) -> str:
        return self._resolved_device

    @property
    def model_path(self) -> Path:
        return self._model_path

    def infer(self, input_tensor: NDArray[np.float32]) -> list[NDArray[np.float32]]:
        """Run synchronous inference on a contiguous float32 input tensor."""
        contiguous = np.ascontiguousarray(input_tensor, dtype=np.float32)
        self._infer_request.infer({0: contiguous})
        return [
            np.array(self._infer_request.get_output_tensor(i).data, dtype=np.float32, copy=True)
            for i in range(self._num_outputs)
        ]
