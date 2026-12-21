"""Geometry, NMS, JPEG helpers, and 5-point Umeyama face alignment."""

from __future__ import annotations

import cv2
import numpy as np
from numpy.typing import NDArray

# Standard 5-point ArcFace 112x112 destination landmarks:
# [left_eye, right_eye, nose, left_mouth, right_mouth]
ARCFACE_DST_112: NDArray[np.float32] = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


def compute_iou(
    box_a: tuple[int, int, int, int],
    box_b: tuple[int, int, int, int],
) -> float:
    """Compute Intersection-over-Union between two ``(x1, y1, x2, y2)`` boxes."""
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    inter_w = max(0, ix2 - ix1)
    inter_h = max(0, iy2 - iy1)
    inter = inter_w * inter_h
    if inter <= 0:
        return 0.0
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    union = area_a + area_b - inter
    if union <= 0:
        return 0.0
    return float(inter) / float(union)


def nms_boxes(
    boxes: NDArray[np.float32],
    scores: NDArray[np.float32],
    iou_threshold: float,
) -> list[int]:
    """Pure-numpy greedy Non-Maximum Suppression returning kept indices."""
    if len(boxes) == 0:
        return []
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = np.argsort(scores)[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        union = areas[i] + areas[rest] - inter
        iou = np.where(union > 0.0, inter / union, 0.0)
        order = rest[iou <= iou_threshold]
    return keep


def clamp_bbox(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    width: int,
    height: int,
) -> tuple[int, int, int, int]:
    """Clamp floating-point box coordinates inside ``[0, width] x [0, height]``."""
    cx1 = max(0, min(width - 1, int(round(x1))))
    cy1 = max(0, min(height - 1, int(round(y1))))
    cx2 = max(cx1 + 1, min(width, int(round(x2))))
    cy2 = max(cy1 + 1, min(height, int(round(y2))))
    return (cx1, cy1, cx2, cy2)


def estimate_similarity_transform(
    src: NDArray[np.float32],
    dst: NDArray[np.float32],
) -> NDArray[np.float32]:
    """Estimate 2D similarity transform matrix ``(2, 3)`` using Umeyama's algorithm.

    Maps 2D points ``src`` (shape ``(N, 2)``) to ``dst`` (shape ``(N, 2)``)
    via uniform scale, rotation, and translation without reflection.
    """
    src_f = np.asarray(src, dtype=np.float64)
    dst_f = np.asarray(dst, dtype=np.float64)
    num = src_f.shape[0]
    src_mean = src_f.mean(axis=0)
    dst_mean = dst_f.mean(axis=0)
    src_demean = src_f - src_mean
    dst_demean = dst_f - dst_mean

    src_var = float(np.sum(src_demean**2) / num)
    if src_var < 1e-12:
        # Degenerate landmarks; fall back to identity translation
        t = dst_mean - src_mean
        return np.array([[1.0, 0.0, t[0]], [0.0, 1.0, t[1]]], dtype=np.float32)

    cov = (dst_demean.T @ src_demean) / num
    u, s, vt = np.linalg.svd(cov)
    d = np.ones(2, dtype=np.float64)
    if np.linalg.det(cov) < 0.0:
        d[1] = -1.0

    rot = u @ np.diag(d) @ vt
    if np.linalg.det(u) * np.linalg.det(vt) < 0.0 and np.linalg.det(cov) == 0.0:
        d[1] = -1.0
        rot = u @ np.diag(d) @ vt

    scale = float(np.sum(s * d)) / src_var
    trans = dst_mean - scale * (rot @ src_mean)

    mat = np.zeros((2, 3), dtype=np.float32)
    mat[:, :2] = (scale * rot).astype(np.float32)
    mat[:, 2] = trans.astype(np.float32)
    return mat


def align_face(
    frame_bgr: NDArray[np.uint8],
    landmarks: NDArray[np.float32],
    output_size: int = 112,
) -> NDArray[np.uint8]:
    """Align a face to the standard ``112x112`` ArcFace template via 5-point Umeyama transform."""
    dst = ARCFACE_DST_112 * (float(output_size) / 112.0)
    mat = estimate_similarity_transform(np.asarray(landmarks, dtype=np.float32), dst)
    aligned = cv2.warpAffine(
        frame_bgr,
        mat,
        (output_size, output_size),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0),
    )
    return np.asarray(aligned, dtype=np.uint8)


def crop_face_with_margin(
    frame_bgr: NDArray[np.uint8],
    bbox: tuple[int, int, int, int],
    margin_ratio: float = 0.25,
) -> NDArray[np.uint8]:
    """Crop a face region with contextual margin for UI thumbnails."""
    h, w = frame_bgr.shape[:2]
    x1, y1, x2, y2 = bbox
    bw = max(1, x2 - x1)
    bh = max(1, y2 - y1)
    pad_x = int(round(bw * margin_ratio))
    pad_y = int(round(bh * margin_ratio))
    cx1 = max(0, x1 - pad_x)
    cy1 = max(0, y1 - pad_y)
    cx2 = min(w, x2 + pad_x)
    cy2 = min(h, y2 + pad_y)
    crop = frame_bgr[cy1:cy2, cx1:cx2]
    if crop.size == 0:
        return frame_bgr
    return np.ascontiguousarray(crop)


REVIEW_SNAPSHOT_MAX_WIDTH = 1280


def encode_jpeg(image_bgr: NDArray[np.uint8], quality: int = 85) -> bytes:
    """Encode a BGR numpy image to JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", image_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
    if not ok:
        raise ValueError("Failed to encode image to JPEG")
    return buf.tobytes()


def encode_snapshot_jpeg(
    image_bgr: NDArray[np.uint8],
    *,
    quality: int = 85,
    max_width: int = REVIEW_SNAPSHOT_MAX_WIDTH,
) -> bytes:
    """Downscale wide frames to ``max_width`` (preserving aspect ratio) before JPEG encoding."""
    h, w = image_bgr.shape[:2]
    if max_width > 0 and w > max_width:
        scale = float(max_width) / float(w)
        new_h = max(1, int(round(h * scale)))
        resized = cv2.resize(image_bgr, (int(max_width), new_h), interpolation=cv2.INTER_AREA)
        return encode_jpeg(np.asarray(resized, dtype=np.uint8), quality=quality)
    return encode_jpeg(image_bgr, quality=quality)


def decode_jpeg(data: bytes) -> NDArray[np.uint8] | None:
    """Decode JPEG/PNG/WebP bytes into a BGR uint8 numpy array, or ``None`` if invalid."""
    if not data:
        return None
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None or img.size == 0:
        return None
    return np.asarray(img, dtype=np.uint8)


def l2_normalize(vec: NDArray[np.float32]) -> NDArray[np.float32]:
    """Return a float32 L2-normalized copy of ``vec``."""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        return np.zeros_like(arr, dtype=np.float32)
    return (arr / norm).astype(np.float32)
