"""Pure face quality evaluation implementing the 'stillest sharpest frontal face' gates."""

from __future__ import annotations

import math

import cv2
import numpy as np
from numpy.typing import NDArray

from ha_vision_engine.contracts import FaceQuality, VisionSettings

_INNER_FACE_Y = (22, 88)
_INNER_FACE_X = (18, 94)
_EYE_BAND_Y = (22, 58)
_EYE_BAND_X = (16, 96)
_DENOISE_KERNEL = (3, 3)
_DENOISE_SIGMA = 0.6
_EYE_TENENGRAD_SCALE = 35.0
_FORESHORTEN_RATIO = 0.60
_FORESHORTEN_OFFSET = 0.25
_MIN_MOUTH_EYE_RATIO = 0.45
_MAX_MOUTH_EYE_RATIO = 1.55
_MIN_BBOX_ASPECT = 0.50
_MAX_BBOX_ASPECT = 1.60
_LANDMARK_BBOX_MARGIN = 0.15


def to_grayscale(image: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Convert a BGR uint8 image to single-channel grayscale (pass-through if already 2D)."""
    if image.ndim == 2:
        return image
    return np.asarray(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), dtype=np.uint8)


def _crop_aligned_roi(
    gray: NDArray[np.uint8],
    y_bounds: tuple[int, int],
    x_bounds: tuple[int, int],
) -> NDArray[np.uint8]:
    """Slice an ArcFace-112 ROI, scaling proportionally if ``gray`` is not 112x112."""
    h, w = gray.shape[:2]
    if h == 112 and w == 112:
        return gray[y_bounds[0] : y_bounds[1], x_bounds[0] : x_bounds[1]]
    y1 = min(h - 1, max(0, int(round(h * y_bounds[0] / 112.0))))
    y2 = min(h, max(y1 + 1, int(round(h * y_bounds[1] / 112.0))))
    x1 = min(w - 1, max(0, int(round(w * x_bounds[0] / 112.0))))
    x2 = min(w, max(x1 + 1, int(round(w * x_bounds[1] / 112.0))))
    return gray[y1:y2, x1:x2]


def _denoise_aligned_gray(aligned_face: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Convert to grayscale and apply light Gaussian denoise to suppress codec ringing."""
    gray = to_grayscale(aligned_face)
    return np.asarray(
        cv2.GaussianBlur(gray, _DENOISE_KERNEL, sigmaX=_DENOISE_SIGMA),
        dtype=np.uint8,
    )


def _eye_tenengrad_from_denoised(denoised_gray: NDArray[np.uint8]) -> float:
    """Compute Sobel gradient energy (Tenengrad) on the aligned eye band ``[22:58, 16:96]``."""
    eye_roi = _crop_aligned_roi(denoised_gray, _EYE_BAND_Y, _EYE_BAND_X)
    gx = cv2.Sobel(eye_roi, cv2.CV_64F, 1, 0, ksize=3)
    gy = cv2.Sobel(eye_roi, cv2.CV_64F, 0, 1, ksize=3)
    return float(np.mean(gx * gx + gy * gy))


def compute_eye_tenengrad(aligned_face: NDArray[np.uint8]) -> float:
    """Compute Sobel gradient energy on the denoised eye band of an aligned 112x112 face."""
    denoised = _denoise_aligned_gray(aligned_face)
    return _eye_tenengrad_from_denoised(denoised)


def compute_sharpness(aligned_face: NDArray[np.uint8]) -> float:
    """Compute anti-blur sharpness combining inner-face Laplacian variance and eye Tenengrad.

    Crops strictly to the inner face ROI ``[22:88, 18:94]`` (excluding collars, hair,
    and background edges) after light ``3x3`` Gaussian denoising (``sigmaX=0.6``), and
    takes the minimum against scaled eye-band ``[22:58, 16:96]`` Sobel gradient energy
    so smeared eyes cannot be masked by sharp outer borders or lower-face texture.
    """
    denoised = _denoise_aligned_gray(aligned_face)
    inner_roi = _crop_aligned_roi(denoised, _INNER_FACE_Y, _INNER_FACE_X)
    inner_laplacian = float(cv2.Laplacian(inner_roi, cv2.CV_64F).var())
    eye_tenengrad_scaled = _eye_tenengrad_from_denoised(denoised) / _EYE_TENENGRAD_SCALE
    return float(min(inner_laplacian, eye_tenengrad_scaled))


def _project_landmarks_upright(
    pts: NDArray[np.float32],
) -> tuple[float, float, float, float, float, float, float, float] | None:
    """Project 5 SCRFD landmarks into the roll-compensated eye-axis ``(u, v)`` frame.

    Origin sits at the midpoint between left and right eyes:
    - ``u`` points along ``left_eye -> right_eye``
    - ``v`` points downward perpendicular to the eye line

    Returns ``(dx, inter_eye, roll_deg, nose_u, nose_v, lm_u, rm_u, mouth_mid_v)``
    or ``None`` if landmarks are degenerate.
    """
    if pts.shape != (5, 2) or not bool(np.all(np.isfinite(pts))):
        return None
    left_eye, right_eye, nose, left_mouth, right_mouth = pts
    dx = float(right_eye[0] - left_eye[0])
    dy = float(right_eye[1] - left_eye[1])
    inter_eye = math.hypot(dx, dy)
    if inter_eye <= 1e-6:
        return None

    ux, uy = dx / inter_eye, dy / inter_eye
    vx, vy = -uy, ux
    eyes_mid_x = 0.5 * (float(left_eye[0]) + float(right_eye[0]))
    eyes_mid_y = 0.5 * (float(left_eye[1]) + float(right_eye[1]))

    nose_dx = float(nose[0]) - eyes_mid_x
    nose_dy = float(nose[1]) - eyes_mid_y
    nose_u = nose_dx * ux + nose_dy * uy
    nose_v = nose_dx * vx + nose_dy * vy

    lm_u = (float(left_mouth[0]) - eyes_mid_x) * ux + (float(left_mouth[1]) - eyes_mid_y) * uy
    rm_u = (float(right_mouth[0]) - eyes_mid_x) * ux + (float(right_mouth[1]) - eyes_mid_y) * uy

    mouth_mid_x = 0.5 * (float(left_mouth[0]) + float(right_mouth[0]))
    mouth_mid_y = 0.5 * (float(left_mouth[1]) + float(right_mouth[1]))
    mouth_mid_v = (mouth_mid_x - eyes_mid_x) * vx + (mouth_mid_y - eyes_mid_y) * vy

    roll_deg = abs(math.degrees(math.atan2(dy, dx)))
    return dx, inter_eye, roll_deg, nose_u, nose_v, lm_u, rm_u, mouth_mid_v


def compute_pose_3d(landmarks: NDArray[np.float32]) -> tuple[float, float, float]:
    """Estimate roll-compensated frontal pose ``(yaw_proxy, pitch_proxy, roll_deg)``.

    Landmarks order: ``[left_eye, right_eye, nose, left_mouth, right_mouth]``.
    All horizontal/vertical offsets are measured in the roll-compensated eye-axis
    frame ``(u, v)`` so in-plane head tilt does not inject spurious yaw or pitch:
    - ``yaw_proxy = abs(nose_u) / inter_eye_dist``
    - ``pitch_proxy = abs(nose_v / face_h - 0.50)``, penalized when
      ``face_h / inter_eye < 0.60`` (severe looking-down/up vertical foreshortening)
    - ``roll_deg = abs(atan2(right_eye_y - left_eye_y, right_eye_x - left_eye_x))`` in degrees
    """
    pts = np.asarray(landmarks, dtype=np.float32)
    projected = _project_landmarks_upright(pts)
    if projected is None:
        return 1.0, 1.0, 90.0
    _dx, inter_eye, roll, nose_u, nose_v, _lm_u, _rm_u, mouth_mid_v = projected

    yaw = abs(nose_u) / inter_eye

    face_h = mouth_mid_v
    if face_h <= 1e-6:
        pitch = 1.0
    else:
        nose_ratio = nose_v / max(face_h, 1e-6)
        pitch = abs(nose_ratio - 0.50)
        aspect = face_h / inter_eye
        if aspect < _FORESHORTEN_RATIO:
            pitch = max(pitch, _FORESHORTEN_RATIO - aspect + _FORESHORTEN_OFFSET)

    return yaw, pitch, roll


def compute_pose(landmarks: NDArray[np.float32]) -> tuple[float, float]:
    """Estimate frontal pose ``(yaw_proxy, roll_deg)`` from 5 SCRFD landmarks."""
    yaw, _pitch, roll = compute_pose_3d(landmarks)
    return yaw, roll


def check_landmark_geometry(
    bbox: tuple[int, int, int, int],
    landmarks: NDArray[np.float32],
) -> bool:
    """Validate anatomical 5-landmark geometry to reject non-face false positives.

    Checks:
    1. Valid bbox aspect ratio in ``[0.50, 1.60]`` and all 5 landmarks contained
       within the face bbox (allowing 15% margin).
    2. Upright landmark ordering (roll-compensated): ``right_eye_x > left_eye_x``,
       ``right_mouth_u > left_mouth_u``, and ``0 < nose_v < mouth_mid_v``.
    3. Mouth-to-eye proportion: ``0.45 <= mouth_width / inter_eye <= 1.55``.
    """
    pts = np.asarray(landmarks, dtype=np.float32)
    projected = _project_landmarks_upright(pts)
    if projected is None:
        return False

    x1, y1, x2, y2 = bbox
    bw = float(x2 - x1)
    bh = float(y2 - y1)
    if bw <= 0.0 or bh <= 0.0:
        return False

    aspect = bw / bh
    if aspect < _MIN_BBOX_ASPECT or aspect > _MAX_BBOX_ASPECT:
        return False

    mx = _LANDMARK_BBOX_MARGIN * bw
    my = _LANDMARK_BBOX_MARGIN * bh
    if (
        bool(np.any(pts[:, 0] < (x1 - mx)))
        or bool(np.any(pts[:, 0] > (x2 + mx)))
        or bool(np.any(pts[:, 1] < (y1 - my)))
        or bool(np.any(pts[:, 1] > (y2 + my)))
    ):
        return False

    dx, inter_eye, _roll, _nose_u, nose_v, lm_u, rm_u, mouth_mid_v = projected
    if dx <= 0.0:
        return False
    if rm_u <= lm_u:
        return False
    if not (0.0 < nose_v < mouth_mid_v):
        return False

    mouth_width = float(np.linalg.norm(pts[4] - pts[3]))
    mouth_ratio = mouth_width / inter_eye
    return _MIN_MOUTH_EYE_RATIO <= mouth_ratio <= _MAX_MOUTH_EYE_RATIO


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


def compute_quality_score(
    *,
    sharpness: float,
    size: int,
    yaw: float,
    pitch: float,
    roll: float,
    motion: float,
    settings: VisionSettings,
    static: bool = False,
) -> float:
    """Compute the weighted composite quality score in ``[0.0, 1.0]``."""
    sharp_half = max(settings.min_sharpness * 2.0, 1.0)
    sharp_norm = sharpness / (sharpness + sharp_half) if sharpness > 0.0 else 0.0

    still_norm = 1.0 if static else max(0.0, 1.0 - motion / max(settings.max_motion, 1e-6))

    yaw_norm = max(0.0, 1.0 - yaw / max(settings.max_yaw, 1e-6))
    pitch_norm = max(0.0, 1.0 - pitch / max(settings.max_pitch, 1e-6))
    roll_norm = max(0.0, 1.0 - roll / max(settings.max_roll_deg, 1e-6))
    frontal_norm = (yaw_norm + pitch_norm + roll_norm) / 3.0

    size_denom = max(float(settings.min_face_size) * 2.5, 1.0)
    size_norm = min(1.0, max(0.0, float(size) / size_denom))

    score = (
        0.35 * sharp_norm
        + 0.30 * still_norm
        + 0.20 * frontal_norm
        + 0.15 * size_norm
    )
    return min(1.0, max(0.0, float(score)))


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
    track, motion is set to ``1.0`` and ``"moving"`` is appended so a single-frame
    detection can never pass without temporal stillness confirmation.
    In static mode (``static=True``), motion is set to ``0.0`` and never rejected.
    """
    x1, y1, x2, y2 = bbox
    size = max(0, min(int(x2 - x1), int(y2 - y1)))
    aligned_gray = to_grayscale(aligned_bgr)
    sharpness = compute_sharpness(aligned_gray)
    yaw, pitch, roll = compute_pose_3d(landmarks)
    geometry_ok = check_landmark_geometry(bbox, landmarks)

    has_prev = prev_landmarks is not None and prev_aligned_gray is not None
    if static:
        motion = 0.0
    elif has_prev:
        assert prev_landmarks is not None and prev_aligned_gray is not None
        motion = compute_face_motion(landmarks, prev_landmarks, aligned_gray, prev_aligned_gray)
    else:
        motion = 1.0

    reasons: list[str] = []
    if size < settings.min_face_size:
        reasons.append("too_small")
    if sharpness < settings.min_sharpness:
        reasons.append("blurry")
    if (
        not geometry_ok
        or yaw > settings.max_yaw
        or pitch > settings.max_pitch
        or roll > settings.max_roll_deg
    ):
        reasons.append("not_frontal")
    if det_score < settings.min_det_score:
        reasons.append("low_confidence")
    if not static and (not has_prev or motion > settings.max_motion):
        reasons.append("moving")

    score = compute_quality_score(
        sharpness=sharpness,
        size=size,
        yaw=yaw,
        pitch=pitch,
        roll=roll,
        motion=motion,
        settings=settings,
        static=static,
    )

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
        pitch=pitch,
    )
