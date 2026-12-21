# HA Vision Engine ONNX Models

The vision core runs directly on **OpenVINO Runtime** with ONNX models — no `insightface` or `ultralytics` packages are needed at runtime.

## Required Model Files

Place these files in `/app/models` (or set `HA_VISION_MODELS_DIR`):

| Role | Default (`buffalo_l`) | Lightweight fallback (`buffalo_s`) | Env Override |
| :--- | :--- | :--- | :--- |
| Person detection | `yolo11n.onnx` | `yolo11n.onnx` | `HA_VISION_PERSON_MODEL` |
| Face detection + 5 landmarks | `det_10g.onnx` | `det_500m.onnx` | `HA_VISION_FACE_DET_MODEL` |
| Face embedding (512-D ArcFace) | `w600k_r50.onnx` | `w600k_mbf.onnx` | `HA_VISION_FACE_REC_MODEL` |

When env overrides are not set, `resolve_model_paths()` prefers `buffalo_l` (`det_10g.onnx`, `w600k_r50.onnx`) and automatically falls back to `buffalo_s` (`det_500m.onnx`, `w600k_mbf.onnx`) if present.

## Preparing Models

The Docker multi-stage build runs `prepare_models.py` automatically. To prepare models locally:

```bash
# Download InsightFace buffalo_l only (no extra dependencies, stdlib only)
python engine/models/prepare_models.py --output-dir engine/models --skip-yolo

# Full preparation including YOLO11n ONNX export (requires ultralytics + onnx in builder env)
python engine/models/prepare_models.py --output-dir /app/models --pack buffalo_l
```
