"""Pure numpy/cv2 InsightFace SCRFD face + 5-landmark detector on OpenVINO Runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.vision.backends.openvino_runtime import OpenVINOModel
from ha_vision_engine.vision.geometry import clamp_bbox, nms_boxes
from ha_vision_engine.vision.protocols import FaceDetection, FaceDetector


def preprocess_scrfd(
    frame_bgr: NDArray[np.uint8],
    input_size: tuple[int, int] = (640, 640),
) -> tuple[NDArray[np.float32], float]:
    """Resize preserving aspect ratio into top-left of a zero-padded canvas and normalize.

    Matches InsightFace ``SCRFD`` preprocessing exactly:
    RGB order, ``(pixel - 127.5) / 128.0``, shape ``(1, 3, input_h, input_w)``.
    """
    input_w, input_h = input_size
    orig_h, orig_w = frame_bgr.shape[:2]
    im_ratio = float(orig_h) / float(orig_w)
    model_ratio = float(input_h) / float(input_w)

    if im_ratio > model_ratio:
        new_h = input_h
        new_w = max(1, int(round(new_h / im_ratio)))
    else:
        new_w = input_w
        new_h = max(1, int(round(new_w * im_ratio)))

    det_scale = float(new_h) / float(orig_h)
    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    canvas = np.zeros((input_h, input_w, 3), dtype=np.uint8)
    canvas[:new_h, :new_w, :] = resized

    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
    tensor = (rgb.astype(np.float32) - 127.5) / 128.0
    tensor = np.transpose(tensor, (2, 0, 1))[np.newaxis, ...]
    return np.ascontiguousarray(tensor, dtype=np.float32), det_scale


def generate_scrfd_anchors(
    input_size: tuple[int, int],
    stride: int,
    num_anchors: int = 2,
) -> NDArray[np.float32]:
    """Generate SCRFD anchor center coordinates ``(N, 2)`` for a given FPN stride."""
    input_w, input_h = input_size
    feat_h = input_h // stride
    feat_w = input_w // stride
    centers = np.stack(np.mgrid[:feat_h, :feat_w][::-1], axis=-1).astype(np.float32)
    centers = (centers * float(stride)).reshape((-1, 2))
    if num_anchors > 1:
        centers = np.stack([centers] * num_anchors, axis=1).reshape((-1, 2))
    return centers


def postprocess_scrfd(
    outputs: list[NDArray[np.float32]],
    orig_shape: tuple[int, int],
    det_scale: float,
    *,
    score_threshold: float = 0.25,
    iou_threshold: float = 0.4,
    input_size: tuple[int, int] = (640, 640),
    strides: tuple[int, ...] = (8, 16, 32),
    num_anchors: int = 2,
    anchor_cache: dict[int, NDArray[np.float32]] | None = None,
) -> list[FaceDetection]:
    """Decode SCRFD multi-stride outputs (scores, bboxes, 5 keypoints) with NMS.

    Matches output tensors to strides by ``(anchor_count, last_dim)`` so decoding
    remains invariant to ONNX/OpenVINO output ordering.
    """
    orig_h, orig_w = orig_shape
    input_w, input_h = input_size

    expected_counts = {
        (input_h // stride) * (input_w // stride) * num_anchors: stride for stride in strides
    }

    scores_by_stride: dict[int, NDArray[np.float32]] = {}
    bboxes_by_stride: dict[int, NDArray[np.float32]] = {}
    kps_by_stride: dict[int, NDArray[np.float32]] = {}

    for raw in outputs:
        arr = np.asarray(raw, dtype=np.float32)
        if arr.ndim == 3 and arr.shape[0] == 1:
            arr = arr[0]
        if arr.ndim == 1:
            arr = arr[:, np.newaxis]
        if arr.ndim != 2:
            continue
        n_anchors, last_dim = arr.shape
        stride = expected_counts.get(n_anchors)
        if stride is None:
            continue
        if last_dim == 1:
            scores_by_stride[stride] = arr[:, 0]
        elif last_dim == 4:
            bboxes_by_stride[stride] = arr
        elif last_dim == 10:
            kps_by_stride[stride] = arr

    all_scores: list[NDArray[np.float32]] = []
    all_bboxes: list[NDArray[np.float32]] = []
    all_kps: list[NDArray[np.float32]] = []

    inv_scale = 1.0 / max(det_scale, 1e-6)

    for stride in strides:
        if stride not in scores_by_stride or stride not in bboxes_by_stride:
            continue
        scores = scores_by_stride[stride]
        pos_idx = np.where(scores >= score_threshold)[0]
        if pos_idx.size == 0:
            continue

        if anchor_cache is not None and stride in anchor_cache:
            anchors = anchor_cache[stride]
        else:
            anchors = generate_scrfd_anchors(input_size, stride, num_anchors=num_anchors)
            if anchor_cache is not None:
                anchor_cache[stride] = anchors

        sel_anchors = anchors[pos_idx]
        sel_scores = scores[pos_idx]
        bbox_preds = bboxes_by_stride[stride][pos_idx] * float(stride)

        x1 = sel_anchors[:, 0] - bbox_preds[:, 0]
        y1 = sel_anchors[:, 1] - bbox_preds[:, 1]
        x2 = sel_anchors[:, 0] + bbox_preds[:, 2]
        y2 = sel_anchors[:, 1] + bbox_preds[:, 3]
        decoded_boxes = np.stack([x1, y1, x2, y2], axis=1) * inv_scale

        if stride in kps_by_stride:
            kps_preds = kps_by_stride[stride][pos_idx] * float(stride)
            decoded_kps = np.empty((pos_idx.size, 5, 2), dtype=np.float32)
            for k in range(5):
                decoded_kps[:, k, 0] = (sel_anchors[:, 0] + kps_preds[:, 2 * k]) * inv_scale
                decoded_kps[:, k, 1] = (sel_anchors[:, 1] + kps_preds[:, 2 * k + 1]) * inv_scale
        else:
            # Synthesize approximate landmarks from bbox if a detector without kps is used
            decoded_kps = np.empty((pos_idx.size, 5, 2), dtype=np.float32)
            bw = decoded_boxes[:, 2] - decoded_boxes[:, 0]
            bh = decoded_boxes[:, 3] - decoded_boxes[:, 1]
            decoded_kps[:, 0] = np.stack(
                [decoded_boxes[:, 0] + 0.35 * bw, decoded_boxes[:, 1] + 0.35 * bh], axis=1
            )
            decoded_kps[:, 1] = np.stack(
                [decoded_boxes[:, 0] + 0.65 * bw, decoded_boxes[:, 1] + 0.35 * bh], axis=1
            )
            decoded_kps[:, 2] = np.stack(
                [decoded_boxes[:, 0] + 0.50 * bw, decoded_boxes[:, 1] + 0.55 * bh], axis=1
            )
            decoded_kps[:, 3] = np.stack(
                [decoded_boxes[:, 0] + 0.38 * bw, decoded_boxes[:, 1] + 0.78 * bh], axis=1
            )
            decoded_kps[:, 4] = np.stack(
                [decoded_boxes[:, 0] + 0.62 * bw, decoded_boxes[:, 1] + 0.78 * bh], axis=1
            )

        all_scores.append(sel_scores.astype(np.float32, copy=False))
        all_bboxes.append(decoded_boxes.astype(np.float32, copy=False))
        all_kps.append(decoded_kps)

    if not all_scores:
        return []

    merged_scores = np.concatenate(all_scores, axis=0)
    merged_boxes = np.concatenate(all_bboxes, axis=0)
    merged_kps = np.concatenate(all_kps, axis=0)

    keep = nms_boxes(merged_boxes, merged_scores, iou_threshold)
    detections: list[FaceDetection] = []
    for idx in keep:
        bx1, by1, bx2, by2 = merged_boxes[idx]
        bbox = clamp_bbox(float(bx1), float(by1), float(bx2), float(by2), orig_w, orig_h)
        detections.append(
            FaceDetection(
                bbox=bbox,
                score=float(merged_scores[idx]),
                landmarks=merged_kps[idx].astype(np.float32, copy=True),
            )
        )
    return detections


class OpenVINOScrfdFaceDetector(FaceDetector):
    """OpenVINO Runtime implementation of ``FaceDetector`` for SCRFD ONNX models."""

    def __init__(
        self,
        model_path: Path,
        *,
        device: str = "AUTO",
        input_size: tuple[int, int] = (640, 640),
        iou_threshold: float = 0.4,
        core: Any | None = None,
    ) -> None:
        self._input_size = input_size
        self._iou_threshold = float(iou_threshold)
        self._anchor_cache: dict[int, NDArray[np.float32]] = {}
        self._model = OpenVINOModel(
            model_path,
            device=device,
            fixed_input_shape=(1, 3, input_size[1], input_size[0]),
            core=core,
        )

    @property
    def resolved_device(self) -> str:
        return self._model.resolved_device

    def detect(
        self,
        frame_bgr: NDArray[np.uint8],
        score_threshold: float = 0.25,
    ) -> list[FaceDetection]:
        if frame_bgr.size == 0:
            return []
        tensor, det_scale = preprocess_scrfd(frame_bgr, input_size=self._input_size)
        outputs = self._model.infer(tensor)
        if not outputs:
            return []
        return postprocess_scrfd(
            outputs,
            orig_shape=(frame_bgr.shape[0], frame_bgr.shape[1]),
            det_scale=det_scale,
            score_threshold=score_threshold,
            iou_threshold=self._iou_threshold,
            input_size=self._input_size,
            anchor_cache=self._anchor_cache,
        )
