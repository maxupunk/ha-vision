"""YOLO11n ONNX person detector running on OpenVINO Runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.vision.backends.openvino_runtime import OpenVINOModel
from ha_vision_engine.vision.geometry import clamp_bbox, nms_boxes
from ha_vision_engine.vision.protocols import PersonDetection, PersonDetector


def preprocess_yolo(
    frame_bgr: NDArray[np.uint8],
    input_size: int = 640,
) -> tuple[NDArray[np.float32], float, tuple[float, float]]:
    """Letterbox-resize a BGR frame to ``(1, 3, S, S)`` RGB float32 in ``[0, 1]``."""
    h, w = frame_bgr.shape[:2]
    scale = min(float(input_size) / float(w), float(input_size) / float(h))
    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_w = (input_size - new_w) / 2.0
    pad_h = (input_size - new_h) / 2.0

    top = int(round(pad_h - 0.1))
    bottom = input_size - new_h - top
    left = int(round(pad_w - 0.1))
    right = input_size - new_w - left

    padded = cv2.copyMakeBorder(
        resized,
        top,
        bottom,
        left,
        right,
        cv2.BORDER_CONSTANT,
        value=(114, 114, 114),
    )
    rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
    tensor = rgb.astype(np.float32) / 255.0
    tensor = np.transpose(tensor, (2, 0, 1))[np.newaxis, ...]
    return np.ascontiguousarray(tensor, dtype=np.float32), scale, (float(left), float(top))


def postprocess_yolo(
    raw_output: NDArray[np.float32],
    orig_shape: tuple[int, int],
    scale: float,
    pad: tuple[float, float],
    conf_threshold: float,
    *,
    iou_threshold: float = 0.45,
    person_class_id: int = 0,
) -> list[PersonDetection]:
    """Decode Ultralytics YOLO11/YOLOv8 ONNX output for COCO class 0 (person) with NMS.

    Supports standard ``[1, 4+C, N]`` (e.g. ``[1, 84, 8400]``) and transposed ``[1, N, 4+C]``
    outputs, as well as end-to-end NMS outputs ``[1, N, 6]``.
    """
    orig_h, orig_w = orig_shape
    arr = np.asarray(raw_output, dtype=np.float32)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2 or arr.size == 0:
        return []

    pad_x, pad_y = pad
    inv_scale = 1.0 / max(scale, 1e-6)

    # Case 1: end-to-end NMS output [N, 6] -> (x1, y1, x2, y2, score, class_id)
    if arr.shape[1] == 6:
        mask = (arr[:, 5] == float(person_class_id)) & (arr[:, 4] >= conf_threshold)
        selected = arr[mask]
        detections: list[PersonDetection] = []
        for row in selected:
            x1 = (float(row[0]) - pad_x) * inv_scale
            y1 = (float(row[1]) - pad_y) * inv_scale
            x2 = (float(row[2]) - pad_x) * inv_scale
            y2 = (float(row[3]) - pad_y) * inv_scale
            bbox = clamp_bbox(x1, y1, x2, y2, orig_w, orig_h)
            detections.append(PersonDetection(bbox=bbox, confidence=float(row[4])))
        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections

    # Standard Ultralytics export: [4+C, N] (e.g. [84, 8400]) -> transpose to [N, 4+C]
    if arr.shape[0] in (84, 85) and arr.shape[1] not in (84, 85):
        preds = arr.T
    elif arr.shape[1] in (84, 85):
        preds = arr
    else:
        preds = arr.T if arr.shape[0] < arr.shape[1] else arr
    if preds.shape[1] <= 4 + person_class_id:
        return []

    scores = preds[:, 4 + person_class_id]
    keep_mask = scores >= conf_threshold
    if not np.any(keep_mask):
        return []

    filtered = preds[keep_mask]
    filtered_scores = scores[keep_mask].astype(np.float32, copy=False)

    cx = filtered[:, 0]
    cy = filtered[:, 1]
    bw = filtered[:, 2]
    bh = filtered[:, 3]

    x1 = (cx - bw * 0.5 - pad_x) * inv_scale
    y1 = (cy - bh * 0.5 - pad_y) * inv_scale
    x2 = (cx + bw * 0.5 - pad_x) * inv_scale
    y2 = (cy + bh * 0.5 - pad_y) * inv_scale

    boxes = np.stack([x1, y1, x2, y2], axis=1).astype(np.float32)
    keep_indices = nms_boxes(boxes, filtered_scores, iou_threshold)

    results: list[PersonDetection] = []
    for idx in keep_indices:
        bx1, by1, bx2, by2 = boxes[idx]
        bbox = clamp_bbox(float(bx1), float(by1), float(bx2), float(by2), orig_w, orig_h)
        results.append(PersonDetection(bbox=bbox, confidence=float(filtered_scores[idx])))
    return results


class OpenVINOYoloPersonDetector(PersonDetector):
    """OpenVINO Runtime implementation of ``PersonDetector`` using YOLO11n ONNX."""

    def __init__(
        self,
        model_path: Path,
        *,
        device: str = "AUTO",
        input_size: int = 640,
        iou_threshold: float = 0.45,
        core: Any | None = None,
    ) -> None:
        self._input_size = int(input_size)
        self._iou_threshold = float(iou_threshold)
        self._model = OpenVINOModel(
            model_path,
            device=device,
            fixed_input_shape=(1, 3, self._input_size, self._input_size),
            core=core,
        )

    @property
    def resolved_device(self) -> str:
        return self._model.resolved_device

    def detect(
        self,
        frame_bgr: NDArray[np.uint8],
        conf_threshold: float,
    ) -> list[PersonDetection]:
        if frame_bgr.size == 0:
            return []
        tensor, scale, pad = preprocess_yolo(frame_bgr, input_size=self._input_size)
        outputs = self._model.infer(tensor)
        if not outputs:
            return []
        return postprocess_yolo(
            outputs[0],
            orig_shape=(frame_bgr.shape[0], frame_bgr.shape[1]),
            scale=scale,
            pad=pad,
            conf_threshold=conf_threshold,
            iou_threshold=self._iou_threshold,
        )
