"""Pure face quality evaluation implementing the 'stillest sharpest frontal face' gates."""

from __future__ import annotations

import math

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import FaceQuality, VisionSettings


def to_grayscale(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Convert a BGR uint8 image to single-channel grayscale (pass-through if already 2D)."""
    if image.ndim == 2:
        return image
    return np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), dtype=np.uint8)


def compute_sharpness(aligned_face: NDArray[np.uint8]) -> float:
    """Compute Laplacian variance on a grayscale aligned 112x112 face crop."""
    gray = to_grayscale(aligned_face)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def compute_pose(landmarks: NDArray[np.float32]) -> tuple[float, float]:
    """Estimate frontal pose ``(yaw_proxy, roll_deg)`` from 5 SCRFD landmarks.

    Landmarks order: ``[left_eye, right_eye, nose, left_mouth, right_mouth]``.
    - ``yaw_proxy = abs(nose_x - eyes_mid_x) / inter_eye_dist``
    - ``roll_deg = abs(atan2(right_eye_y - left_eye_y, right_eye_x - left_eye_x))`` in degrees
    """
    pts = np.asarray(landmarks, dtype=np.float32)
    if pts.shape != (5, 2):
        return 1.0, 90.0
    left_eye = pts[0]
    right_eye = pts[1]
    nose = pts[2]
    inter_eye = float(np.linalg.norm(right_eye - left_eye))
    if inter_eye <= 1e-6:
        return 1.0, 90.0
    eyes_mid_x = 0.5 * (float(left_eye[0]) + float(right_eye[0]))
    yaw = abs(float(nose[0]) - eyes_mid_x) / inter_eye
    dx = float(right_eye[0] - left_eye[0])
    dy = float(right_eye[1] - left_eye[1])
    roll = abs(math.degrees(math.atan2(dy, dx)))
    return yaw, roll


def compute_face_motion(
    landmarks: NDArray[np.float32],
    prev_landmarks: NDArray[np.float32],
    aligned_gray: NDArray[np.uint8],
    prev_aligned_gray: NDArray[np.uint8],
) -> float:
    """Compute face stillness/motion metric between two consecutive frames of the same track.

    Combines mean 5-landmark displacement normalized by inter-ocular distance with
    normalized mean absolute difference between aligned 112x112 grayscale crops.
    """
    pts = np.asarray(landmarks, dtype=np.float32)
    prev_pts = np.asarray(prev_landmarks, dtype=np.float32)
    inter_eye = max(float(np.linalg.norm(pts[1] - pts[0])), 1e-6)
    landmark_disp = float(np.mean(np.linalg.norm(pts - prev_pts, axis=1))) / inter_eye

    if aligned_gray.shape != prev_aligned_gray.shape:
        resized_prev = cv2.resize(
            prev_aligned_gray,
            (aligned_gray.shape[1], aligned_gray.shape[0]),
            interpolation=cv2.INTER_AREA,
        )
    else:
        resized_prev = prev_aligned_gray
    crop_diff = float(
        np.mean(np.abs(aligned_gray.astype(np.float32) - resized_prev.astype(np.float32)))
    ) / 255.0

    return float(0.6 * landmark_disp + 0.4 * crop_diff)


def evaluate_face_quality(
    *,
    bbox: tuple[int, int, int, int],
    det_score: float,
    landmarks: NDArray[np.float32],
    aligned_bgr: NDArray[np.uint8],
    settings: VisionSettings,
    prev_landmarks: NDArray[np.float32] | None = None,
    prev_aligned_gray: NDArray[np.uint8] | None = None,
    static: bool = False,
) -> FaceQuality:
    """Evaluate all quality gates and compute the weighted composite quality score.

    In stream mode (``static=False``), when no previous frame exists yet for a face
    track, motion defaults to ``0.5 * settings.max_motion`` so a single-frame face can
    still pass while any subsequently confirmed still frame scores strictly higher.
    In static mode (``static=True``), motion is set to ``0.0`` and never rejected.
    """
    x1, y1, x2, y2 = bbox
    size = max(0, min(int(x2 - x1), int(y2 - y1)))
    aligned_gray = to_grayscale(aligned_bgr)
    sharpness = compute_sharpness(aligned_gray)
    yaw, roll = compute_pose(landmarks)

    if static:
        motion = 0.0
    elif prev_landmarks is not None and prev_aligned_gray is not None:
        motion = compute_face_motion(landmarks, prev_landmarks, aligned_gray, prev_aligned_gray)
    else:
        motion = 0.5 * settings.max_motion

    reasons: list[str] = []
    if size < settings.min_face_size:
        reasons.append("too_small")
    if sharpness < settings.min_sharpness:
        reasons.append("blurry")
    if yaw > settings.max_yaw or roll > settings.max_roll_deg:
        reasons.append("not_frontal")
    if det_score < settings.min_det_score:
        reasons.append("low_confidence")
    if not static and motion > settings.max_motion:
        reasons.append("moving")

    sharp_half = max(settings.min_sharpness * 2.0, 1.0)
    sharp_norm = sharpness / (sharpness + sharp_half) if sharpness > 0.0 else 0.0

    still_norm = 1.0 if static else max(0.0, 1.0 - motion / max(settings.max_motion, 1e-6))

    yaw_norm = max(0.0, 1.0 - yaw / max(settings.max_yaw, 1e-6))
    roll_norm = max(0.0, 1.0 - roll / max(settings.max_roll_deg, 1e-6))
    frontal_norm = 0.5 * yaw_norm + 0.5 * roll_norm

    size_denom = max(float(settings.min_face_size) * 2.5, 1.0)
    size_norm = min(1.0, max(0.0, float(size) / size_denom))

    score = (
        0.35 * sharp_norm
        + 0.30 * still_norm
        + 0.20 * frontal_norm
        + 0.15 * size_norm
    )
    score = min(1.0, max(0.0, float(score)))

    return FaceQuality(
        sharpness=sharpness,
        size=size,
        yaw=yaw,
        roll=roll,
        motion=motion,
        det_score=float(det_score),
        score=score,
        passed=len(reasons) == 0,
        reasons=tuple(reasons),
    )
