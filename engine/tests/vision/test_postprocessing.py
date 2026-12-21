"""Unit tests for YOLO11n and SCRFD pre/post-processing and Umeyama 5-point alignment."""

from __future__ import annotations

import numpy as np
import pytest

from ha_vision_engine.vision.backends.arcface_embedder import preprocess_arcface
from ha_vision_engine.vision.backends.openvino_runtime import resolve_model_paths
from ha_vision_engine.vision.backends.scrfd_face import (
    generate_scrfd_anchors,
    postprocess_scrfd,
    preprocess_scrfd,
)
from ha_vision_engine.vision.backends.yolo_person import postprocess_yolo, preprocess_yolo
from ha_vision_engine.vision.geometry import ARCFACE_DST_112, estimate_similarity_transform


def test_yolo_preprocess_and_postprocess_class0_and_nms() -> None:
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    tensor, scale, pad = preprocess_yolo(frame, input_size=640)
    assert tensor.shape == (1, 3, 640, 640)
    assert scale == pytest.approx(1.0)
    assert pad == (0.0, 140.0)

    # Synthetic Ultralytics output [1, 84, 4]:
    # 0: high-conf person at (200, 100)-(300, 300) in original coords -> letterbox y + 140
    # 1: overlapping lower-conf person (should be suppressed by NMS)
    # 2: high-conf non-person (class 2 = car, should be ignored)
    # 3: low-conf person (below threshold)
    raw = np.zeros((1, 84, 4), dtype=np.float32)

    # Candidate 0: cx=250, cy=200+140=340, w=100, h=200, class 0 conf=0.92
    raw[0, 0:4, 0] = [250.0, 340.0, 100.0, 200.0]
    raw[0, 4, 0] = 0.92

    # Candidate 1: slightly shifted duplicate of candidate 0, conf=0.75
    raw[0, 0:4, 1] = [254.0, 342.0, 100.0, 200.0]
    raw[0, 4, 1] = 0.75

    # Candidate 2: class 2 (car) with conf=0.99, class 0 conf=0.01
    raw[0, 0:4, 2] = [100.0, 250.0, 80.0, 80.0]
    raw[0, 4, 2] = 0.01
    raw[0, 6, 2] = 0.99

    # Candidate 3: person below conf_threshold
    raw[0, 0:4, 3] = [500.0, 300.0, 60.0, 120.0]
    raw[0, 4, 3] = 0.35

    detections = postprocess_yolo(
        raw, orig_shape=(360, 640), scale=scale, pad=pad, conf_threshold=0.5
    )
    assert len(detections) == 1
    assert detections[0].bbox == (200, 100, 300, 300)
    assert detections[0].confidence == pytest.approx(0.92, abs=1e-4)


def test_scrfd_preprocess_and_postprocess_decodes_bbox_landmarks_and_nms() -> None:
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    tensor, det_scale = preprocess_scrfd(frame, input_size=(640, 640))
    assert tensor.shape == (1, 3, 640, 640)
    assert det_scale == pytest.approx(0.5)

    # Build 9 SCRFD output tensors for strides (8, 16, 32) with 2 anchors per cell
    strides = (8, 16, 32)
    outputs: list[np.ndarray] = []
    score_tensors: dict[int, np.ndarray] = {}
    bbox_tensors: dict[int, np.ndarray] = {}
    kps_tensors: dict[int, np.ndarray] = {}

    for stride in strides:
        n = (640 // stride) * (640 // stride) * 2
        score_tensors[stride] = np.zeros((n, 1), dtype=np.float32)
        bbox_tensors[stride] = np.zeros((n, 4), dtype=np.float32)
        kps_tensors[stride] = np.zeros((n, 10), dtype=np.float32)

    # Inject a strong face detection on stride 16 at an interior anchor cell (row 10, col 10)
    anchors_16 = generate_scrfd_anchors((640, 640), stride=16, num_anchors=2)
    idx_main = (10 * 40 + 10) * 2
    ax, ay = anchors_16[idx_main]
    score_tensors[16][idx_main, 0] = 0.94
    # l=48, t=64, r=48, b=64 in 640px space -> divided by stride 16 -> [3, 4, 3, 4]
    bbox_tensors[16][idx_main] = [3.0, 4.0, 3.0, 4.0]
    # 5 landmarks offsets in stride units
    kps_tensors[16][idx_main] = [-1.0, -1.0, 1.0, -1.0, 0.0, 0.0, -0.8, 1.5, 0.8, 1.5]

    # Duplicate at same cell second anchor (idx_main + 1) with lower score -> suppressed by NMS
    score_tensors[16][idx_main + 1, 0] = 0.70
    bbox_tensors[16][idx_main + 1] = [3.0, 4.0, 3.0, 4.0]
    kps_tensors[16][idx_main + 1] = kps_tensors[16][idx_main]

    # Shuffle output order to verify order-invariance
    for stride in (32, 8, 16):
        outputs.append(kps_tensors[stride])
        outputs.append(score_tensors[stride])
        outputs.append(bbox_tensors[stride])

    detections = postprocess_scrfd(
        outputs,
        orig_shape=(720, 1280),
        det_scale=det_scale,
        score_threshold=0.5,
        iou_threshold=0.4,
    )

    assert len(detections) == 1
    det = detections[0]
    assert det.score == pytest.approx(0.94, abs=1e-4)
    # Expected box in 1280x720 = (anchor +/- (48, 64)) / 0.5
    exp_x1 = int(round((ax - 48.0) / det_scale))
    exp_y1 = int(round((ay - 64.0) / det_scale))
    exp_x2 = int(round((ax + 48.0) / det_scale))
    exp_y2 = int(round((ay + 64.0) / det_scale))
    assert det.bbox == (exp_x1, exp_y1, exp_x2, exp_y2)
    assert det.landmarks.shape == (5, 2)
    # Nose tip (index 2) has offset (0, 0) -> exactly anchor / det_scale
    assert det.landmarks[2, 0] == pytest.approx(ax / det_scale, abs=1e-3)
    assert det.landmarks[2, 1] == pytest.approx(ay / det_scale, abs=1e-3)


def test_umeyama_similarity_transform_recovers_rotation_scale_and_translation() -> None:
    theta = np.deg2rad(15.0)
    scale = 2.0
    rot = np.array(
        [[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]],
        dtype=np.float32,
    )
    trans = np.array([120.0, 80.0], dtype=np.float32)

    # Apply forward similarity transform to ARCFACE_DST_112 to create synthetic source landmarks
    src = (ARCFACE_DST_112 @ rot.T) * scale + trans
    mat = estimate_similarity_transform(src, ARCFACE_DST_112)

    # Verify mat maps src back to ARCFACE_DST_112 with near-zero error
    ones = np.ones((5, 1), dtype=np.float32)
    projected = np.hstack([src, ones]) @ mat.T
    assert np.allclose(projected, ARCFACE_DST_112, atol=1e-3)


def test_arcface_preprocess_and_model_path_buffalo_s_fallback(tmp_path) -> None:
    face = np.full((112, 112, 3), 255, dtype=np.uint8)
    tensor = preprocess_arcface(face)
    assert tensor.shape == (1, 3, 112, 112)
    assert tensor.dtype == np.float32
    assert float(tensor.min()) == pytest.approx(1.0, abs=1e-4)

    # Create buffalo_s fallback files only
    (tmp_path / "yolo11n.onnx").write_bytes(b"fake")
    (tmp_path / "det_500m.onnx").write_bytes(b"fake")
    (tmp_path / "w600k_mbf.onnx").write_bytes(b"fake")

    paths = resolve_model_paths(tmp_path)
    assert paths.person_model.name == "yolo11n.onnx"
    assert paths.face_det_model.name == "det_500m.onnx"
    assert paths.face_rec_model.name == "w600k_mbf.onnx"
