# syntax=docker/dockerfile:1.7

# -----------------------------------------------------------------------------
# Stage 1: Prepare ONNX models (YOLO11n + InsightFace buffalo_l)
# -----------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS models-builder

ARG INSIGHTFACE_PACK=buffalo_l

ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch + ultralytics + onnx for YOLO11n ONNX export
RUN pip install --upgrade pip && \
    pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision && \
    pip install ultralytics onnx

WORKDIR /build
COPY models/prepare_models.py /build/prepare_models.py
RUN mkdir -p /app/models && \
    python /build/prepare_models.py --output-dir /app/models --pack "${INSIGHTFACE_PACK}"

# -----------------------------------------------------------------------------
# Stage 2: Build Python runtime environment with uv
# -----------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS deps-builder

COPY --from=ghcr.io/astral-sh/uv:0.6 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    VIRTUAL_ENV=/opt/venv

WORKDIR /app
COPY pyproject.toml /app/pyproject.toml
COPY ha_vision_engine /app/ha_vision_engine

RUN uv venv "${VIRTUAL_ENV}" --python 3.12 && \
    uv pip install --python "${VIRTUAL_ENV}/bin/python" --no-cache .

# -----------------------------------------------------------------------------
# Stage 3: Minimal runtime image with FFmpeg + Intel VAAPI/OpenVINO GPU libs
# -----------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HA_VISION_DATA_DIR=/data \
    HA_VISION_MODELS_DIR=/app/models \
    HA_VISION_DEVICE=AUTO \
    HA_VISION_HWACCEL=none

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    ffmpeg \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libva2 \
    libva-drm2 \
    vainfo \
    ocl-icd-libopencl1 \
    && if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
        apt-get install -y --no-install-recommends \
            intel-media-va-driver \
            intel-opencl-icd \
        && ls -la /etc/OpenCL/vendors \
        && test -f /etc/OpenCL/vendors/intel.icd; \
    fi \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=deps-builder /opt/venv /opt/venv
COPY --from=models-builder /app/models /app/models
COPY ha_vision_engine /app/ha_vision_engine
COPY tools /app/tools

RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8765/api/health || exit 1

CMD ["uvicorn", "ha_vision_engine.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8765"]
