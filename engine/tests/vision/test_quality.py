"""Unit tests for pure face quality gates, pose, motion/stillness, and single-face selection."""

from __future__ import annotations

import numpy as np
import pytest

from ha_vision_engine.contracts import (
    FaceQuality,
    FaceShot,
    FaceValidationError,
    VisionSettings,
    select_single_face,
)
from ha_vision_engine.vision.geometry import align_face
from ha_vision_engine.vision.quality import (
    check_landmark_geometry,
    compute_eye_tenengrad,
    compute_pose,
    compute_pose_3d,
    compute_sharpness,
    evaluate_face_quality,
    to_grayscale,
)
from tests.vision.fakes import make_sharp_face_image, make_unit_embedding


def test_vision_settings_defaults_and_face_quality_to_dict_pitch() -> None:
    settings = VisionSettings()
    assert settings.min_sharpness == 80.0
    assert settings.max_motion == 0.05
    assert settings.min_det_score == 0.78
    assert settings.max_pitch == 0.32

    q = FaceQuality(
        sharpness=120.5,
        size=110,
        yaw=0.05,
        roll=2.0,
        motion=0.01,
        det_score=0.92,
        score=0.81,
        passed=True,
        reasons=(),
        pitch=0.04,
    )
    as_dict = q.to_dict()
    assert as_dict["pitch"] == pytest.approx(0.04)

    # Backwards-compatible construction without pitch defaults to 0.0
    q_default = FaceQuality(
        sharpness=120.5,
        size=110,
        yaw=0.05,
        roll=2.0,
        motion=0.01,
        det_score=0.92,
        score=0.81,
        passed=True,
        reasons=(),
    )
    assert q_default.pitch == 0.0


def test_sharp_frontal_large_face_passes_static_gate() -> None:
    settings = VisionSettings()
    img, bbox, landmarks = make_sharp_face_image(face_size=120)
    aligned = align_face(img, landmarks)

    quality = evaluate_face_quality(
        bbox=bbox,
        det_score=0.92,
        landmarks=landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )

    assert quality.passed is True
    assert quality.reasons == ()
    assert quality.size == 120
    assert quality.sharpness >= settings.min_sharpness
    assert quality.yaw <= settings.max_yaw
    assert quality.pitch <= settings.max_pitch
    assert quality.roll <= settings.max_roll_deg
    assert quality.motion == 0.0
    assert 0.5 < quality.score <= 1.0


def test_sharp_border_with_motion_blurred_inner_face_fails_blurry() -> None:
    import cv2

    settings = VisionSettings()

    # Build a realistic 112x112 aligned face with soft natural skin and crisp eyes/brows
    sharp_face = np.full((112, 112, 3), 165, dtype=np.uint8)
    cv2.line(sharp_face, (28, 41), (48, 40), (50, 50, 50), 2)
    cv2.line(sharp_face, (64, 40), (84, 41), (50, 50, 50), 2)
    for ex, ey in [(38, 52), (74, 52)]:
        cv2.ellipse(sharp_face, (ex, ey), (9, 5), 0, 0, 360, (225, 225, 225), -1)
        cv2.circle(sharp_face, (ex, ey), 4, (55, 45, 40), -1)
        cv2.circle(sharp_face, (ex, ey), 2, (15, 15, 15), -1)
        cv2.ellipse(sharp_face, (ex, ey), (9, 5), 0, 0, 360, (35, 35, 35), 1)
    cv2.line(sharp_face, (56, 56), (56, 72), (110, 110, 110), 2)
    cv2.line(sharp_face, (42, 92), (71, 92), (80, 60, 120), 2)

    img_ref, bbox, lm = make_sharp_face_image(face_size=120)
    del img_ref

    q_sharp = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=lm,
        aligned_bgr=sharp_face,
        settings=settings,
        static=True,
    )
    assert q_sharp.passed is True
    assert q_sharp.sharpness >= settings.min_sharpness

    # Apply directional motion blur to the face interior, then paste a razor-sharp
    # collar/cable/background checkerboard around the outer border.
    blur_face = cv2.GaussianBlur(sharp_face, (3, 3), sigmaX=0.8)
    k = 11
    motion_kernel = np.zeros((k, k), dtype=np.float32)
    np.fill_diagonal(motion_kernel, 1.0 / k)
    blur_face = cv2.filter2D(blur_face, -1, motion_kernel)

    yy, xx = np.mgrid[0:112, 0:112]
    outer_mask = (yy < 20) | (yy >= 90) | (xx < 16) | (xx >= 96)
    checker = (((xx // 2) + (yy // 2)) % 2).astype(np.uint8) * 245
    blur_face[outer_mask] = np.stack([checker[outer_mask]] * 3, axis=-1)

    # Full-frame Laplacian would be huge (> 10,000), but inner-face sharpness MUST fail blurry!
    full_lap = float(cv2.Laplacian(to_grayscale(blur_face), cv2.CV_64F).var())
    assert full_lap > 10_000.0

    q_motion_blur = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=lm,
        aligned_bgr=blur_face,
        settings=settings,
        static=True,
    )
    assert q_motion_blur.passed is False
    assert "blurry" in q_motion_blur.reasons
    assert q_motion_blur.sharpness < settings.min_sharpness

    # Smeared eye band with sharp lower face (e.g. beard/teeth) MUST also fail blurry via Tenengrad
    smeared_eyes = np.full((112, 112, 3), 160, dtype=np.uint8)
    yy_low, xx_low = np.mgrid[60:88, 20:92]
    low_chk = (((xx_low // 2) + (yy_low // 2)) % 2).astype(np.uint8) * 180 + 40
    smeared_eyes[60:88, 20:92] = np.stack([low_chk] * 3, axis=-1)
    assert compute_eye_tenengrad(smeared_eyes) < 50.0
    q_smeared_eyes = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=lm,
        aligned_bgr=smeared_eyes,
        settings=settings,
        static=True,
    )
    assert q_smeared_eyes.passed is False
    assert "blurry" in q_smeared_eyes.reasons


def test_looking_down_high_pitch_and_foreshortening_fail_not_frontal() -> None:
    settings = VisionSettings(max_pitch=0.28)
    img, bbox, landmarks = make_sharp_face_image(face_size=120)
    aligned = align_face(img, landmarks)

    # 1. Looking down: nose drops very close to mouth (nose_ratio ~ 0.88 -> pitch ~ 0.38 > 0.28)
    looking_down = landmarks.copy()
    eyes_mid_y = 0.5 * (float(landmarks[0, 1]) + float(landmarks[1, 1]))
    mouth_mid_y = 0.5 * (float(landmarks[3, 1]) + float(landmarks[4, 1]))
    looking_down[2, 1] = eyes_mid_y + 0.88 * (mouth_mid_y - eyes_mid_y)

    q_down = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=looking_down,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_down.passed is False
    assert "not_frontal" in q_down.reasons
    assert q_down.pitch > settings.max_pitch

    # 2. Severe vertical foreshortening (face_h / inter_eye < 0.60)
    foreshortened = landmarks.copy()
    inter_eye = float(np.linalg.norm(landmarks[1] - landmarks[0]))
    short_h = 0.40 * inter_eye
    foreshortened[2, 1] = eyes_mid_y + 0.50 * short_h
    foreshortened[3, 1] = eyes_mid_y + short_h
    foreshortened[4, 1] = eyes_mid_y + short_h

    q_short = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=foreshortened,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_short.passed is False
    assert "not_frontal" in q_short.reasons
    assert q_short.pitch > settings.max_pitch


def test_implausible_landmark_geometry_rejected_as_not_frontal() -> None:
    settings = VisionSettings()
    img, bbox, landmarks = make_sharp_face_image(face_size=120)
    aligned = align_face(img, landmarks)
    assert check_landmark_geometry(bbox, landmarks) is True

    # 1. Inverted nose/mouth (nose below mouth — typical back-of-head/bag false positive)
    inverted = landmarks.copy()
    inverted[2, 1] = float(landmarks[3, 1]) + 10.0
    assert check_landmark_geometry(bbox, inverted) is False
    q_inv = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=inverted,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_inv.passed is False
    assert "not_frontal" in q_inv.reasons

    # 2. Swapped left/right mouth corners (right_mouth_x <= left_mouth_x)
    swapped_mouth = landmarks.copy()
    swapped_mouth[3], swapped_mouth[4] = landmarks[4].copy(), landmarks[3].copy()
    assert check_landmark_geometry(bbox, swapped_mouth) is False
    q_swapped = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=swapped_mouth,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_swapped.passed is False
    assert "not_frontal" in q_swapped.reasons

    # 3. Tiny mouth-to-eye ratio (< 0.45) and giant mouth-to-eye ratio (> 1.55)
    inter_eye = float(np.linalg.norm(landmarks[1] - landmarks[0]))
    mouth_cx = 0.5 * (float(landmarks[3, 0]) + float(landmarks[4, 0]))
    tiny_mouth = landmarks.copy()
    tiny_mouth[3, 0] = mouth_cx - 0.10 * inter_eye
    tiny_mouth[4, 0] = mouth_cx + 0.10 * inter_eye
    assert check_landmark_geometry(bbox, tiny_mouth) is False
    q_tiny = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=tiny_mouth,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_tiny.passed is False
    assert "not_frontal" in q_tiny.reasons

    giant_mouth = landmarks.copy()
    giant_mouth[3, 0] = mouth_cx - 0.90 * inter_eye
    giant_mouth[4, 0] = mouth_cx + 0.90 * inter_eye
    assert check_landmark_geometry(bbox, giant_mouth) is False
    q_giant = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=giant_mouth,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_giant.passed is False
    assert "not_frontal" in q_giant.reasons

    # 4. Landmark far outside bbox (> 15% margin)
    outside = landmarks.copy()
    outside[2, 0] = float(bbox[2]) + 40.0
    assert check_landmark_geometry(bbox, outside) is False

    # 5. Implausible bbox aspect ratio (too wide/flat > 1.60)
    wide_bbox = (60, 80, 260, 180)  # 200x100 -> aspect 2.0
    assert check_landmark_geometry(wide_bbox, landmarks) is False
    q_wide = evaluate_face_quality(
        bbox=wide_bbox,
        det_score=0.95,
        landmarks=landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_wide.passed is False
    assert "not_frontal" in q_wide.reasons


def test_blurry_face_is_rejected_with_blurry_reason() -> None:
    settings = VisionSettings(min_sharpness=60.0)
    img, bbox, landmarks = make_sharp_face_image(face_size=120, blur_ksize=21)
    aligned = align_face(img, landmarks)

    quality = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )

    assert quality.passed is False
    assert "blurry" in quality.reasons
    assert quality.sharpness < settings.min_sharpness


def test_small_face_is_rejected_with_too_small_reason() -> None:
    settings = VisionSettings(min_face_size=80)
    img, bbox, landmarks = make_sharp_face_image(face_size=50)
    aligned = align_face(img, landmarks)

    quality = evaluate_face_quality(
        bbox=bbox,
        det_score=0.9,
        landmarks=landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )

    assert quality.passed is False
    assert "too_small" in quality.reasons
    assert quality.size < 80


def test_turned_head_yaw_and_tilted_roll_rejected_as_not_frontal() -> None:
    settings = VisionSettings(max_yaw=0.35, max_roll_deg=20.0)
    img, bbox, landmarks = make_sharp_face_image(face_size=120)
    aligned = align_face(img, landmarks)

    # Shift nose far right to simulate strong yaw (> 0.35)
    yawed_landmarks = landmarks.copy()
    inter_eye = float(np.linalg.norm(landmarks[1] - landmarks[0]))
    yawed_landmarks[2, 0] += 0.6 * inter_eye
    q_yaw = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=yawed_landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_yaw.passed is False
    assert "not_frontal" in q_yaw.reasons
    assert q_yaw.yaw > settings.max_yaw

    # Tilt eyes ~35 degrees to simulate strong roll (> 20 deg)
    rolled_landmarks = landmarks.copy()
    rolled_landmarks[1, 1] += inter_eye * 0.7
    q_roll = evaluate_face_quality(
        bbox=bbox,
        det_score=0.95,
        landmarks=rolled_landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )
    assert q_roll.passed is False
    assert "not_frontal" in q_roll.reasons
    assert q_roll.roll > settings.max_roll_deg


def test_low_detection_score_rejected() -> None:
    settings = VisionSettings(min_det_score=0.6)
    img, bbox, landmarks = make_sharp_face_image(face_size=120)
    aligned = align_face(img, landmarks)

    quality = evaluate_face_quality(
        bbox=bbox,
        det_score=0.42,
        landmarks=landmarks,
        aligned_bgr=aligned,
        settings=settings,
        static=True,
    )

    assert quality.passed is False
    assert "low_confidence" in quality.reasons


def test_stream_mode_rejects_moving_face_and_rewards_still_face() -> None:
    settings = VisionSettings(max_motion=0.08)
    img1, bbox1, lm1 = make_sharp_face_image(face_center=(160, 120), face_size=120)
    aligned1 = align_face(img1, lm1)
    gray1 = to_grayscale(aligned1)

    # Still frame (identical landmarks and crop)
    q_still = evaluate_face_quality(
        bbox=bbox1,
        det_score=0.95,
        landmarks=lm1,
        aligned_bgr=aligned1,
        settings=settings,
        prev_landmarks=lm1,
        prev_aligned_gray=gray1,
        static=False,
    )
    assert q_still.passed is True
    assert q_still.motion == pytest.approx(0.0, abs=1e-5)

    # Initial frame without prior reference in stream mode MUST NEVER pass (motion=1.0, "moving")
    q_initial = evaluate_face_quality(
        bbox=bbox1,
        det_score=0.95,
        landmarks=lm1,
        aligned_bgr=aligned1,
        settings=settings,
        prev_landmarks=None,
        prev_aligned_gray=None,
        static=False,
    )
    assert q_initial.passed is False
    assert q_initial.motion == pytest.approx(1.0)
    assert "moving" in q_initial.reasons
    assert q_still.score > q_initial.score

    # Missing prev_aligned_gray alone also MUST NEVER pass in stream mode
    q_no_gray = evaluate_face_quality(
        bbox=bbox1,
        det_score=0.95,
        landmarks=lm1,
        aligned_bgr=aligned1,
        settings=settings,
        prev_landmarks=lm1,
        prev_aligned_gray=None,
        static=False,
    )
    assert q_no_gray.passed is False
    assert q_no_gray.motion == pytest.approx(1.0)
    assert "moving" in q_no_gray.reasons

    # Fast-moving face (shifted by 12 pixels relative to ~38px inter-eye -> > 0.30)
    img2, bbox2, lm2 = make_sharp_face_image(face_center=(172, 125), face_size=120, seed=99)
    aligned2 = align_face(img2, lm2)
    q_moving = evaluate_face_quality(
        bbox=bbox2,
        det_score=0.95,
        landmarks=lm2,
        aligned_bgr=aligned2,
        settings=settings,
        prev_landmarks=lm1,
        prev_aligned_gray=gray1,
        static=False,
    )
    assert q_moving.passed is False
    assert "moving" in q_moving.reasons
    assert q_moving.motion > settings.max_motion


def test_compute_pose_and_sharpness_helpers() -> None:
    lm = np.array(
        [[100.0, 100.0], [150.0, 100.0], [125.0, 125.0], [110.0, 145.0], [140.0, 145.0]],
        dtype=np.float32,
    )
    yaw, roll = compute_pose(lm)
    assert yaw == pytest.approx(0.0, abs=1e-5)
    assert roll == pytest.approx(0.0, abs=1e-5)

    yaw3, pitch3, roll3 = compute_pose_3d(lm)
    assert yaw3 == pytest.approx(0.0, abs=1e-5)
    assert pitch3 == pytest.approx(abs(25.0 / 45.0 - 0.5), abs=1e-5)
    assert roll3 == pytest.approx(0.0, abs=1e-5)

    flat = np.full((112, 112, 3), 128, dtype=np.uint8)
    assert compute_sharpness(flat) == pytest.approx(0.0, abs=1e-5)


def _dummy_shot(
    *,
    passed: bool,
    reasons: tuple[str, ...],
    bbox: tuple[int, int, int, int] = (50, 50, 170, 170),
    det_score: float = 0.9,
) -> FaceShot:
    return FaceShot(
        camera_id="upload",
        ts=1.0,
        crop_jpeg=b"\xff\xd8\xff",
        snapshot_jpeg=b"\xff\xd8\xff",
        embedding=make_unit_embedding(7),
        quality=FaceQuality(
            sharpness=150.0 if passed else 20.0,
            size=min(bbox[2] - bbox[0], bbox[3] - bbox[1]),
            yaw=0.05,
            roll=1.0,
            motion=0.0,
            det_score=det_score,
            score=0.85 if passed else 0.2,
            passed=passed,
            reasons=reasons,
        ),
        bbox=bbox,
    )


def test_select_single_face_validation_reasons() -> None:
    with pytest.raises(FaceValidationError) as exc_no:
        select_single_face([])
    assert exc_no.value.reason == "no_face"

    good = _dummy_shot(passed=True, reasons=())
    assert select_single_face([good]) is good

    # Two passing faces -> multiple_faces
    with pytest.raises(FaceValidationError) as exc_multi:
        select_single_face([good, _dummy_shot(passed=True, reasons=())])
    assert exc_multi.value.reason == "multiple_faces"

    # Dominant passing face + tiny background face -> accepts dominant face
    tiny_bg = _dummy_shot(
        passed=False,
        reasons=("too_small",),
        bbox=(0, 0, 30, 30),
        det_score=0.7,
    )
    assert select_single_face([good, tiny_bg]) is good

    # Single blurry face -> blurry
    with pytest.raises(FaceValidationError) as exc_blur:
        select_single_face([_dummy_shot(passed=False, reasons=("blurry",))])
    assert exc_blur.value.reason == "blurry"


def test_compute_pose_3d_is_roll_compensated() -> None:
    import math

    # Perfectly frontal upright landmarks
    lm = np.array(
        [[100.0, 100.0], [150.0, 100.0], [125.0, 122.5], [110.0, 145.0], [140.0, 145.0]],
        dtype=np.float32,
    )
    yaw0, pitch0, roll0 = compute_pose_3d(lm)
    assert yaw0 == pytest.approx(0.0, abs=1e-5)
    assert pitch0 == pytest.approx(0.0, abs=1e-5)
    assert roll0 == pytest.approx(0.0, abs=1e-5)

    # Rotate all 5 landmarks by +15 deg around eyes midpoint (pure in-plane roll)
    center = np.array([125.0, 100.0], dtype=np.float32)
    theta = math.radians(15.0)
    rot = np.array(
        [[math.cos(theta), -math.sin(theta)], [math.sin(theta), math.cos(theta)]],
        dtype=np.float32,
    )
    rolled = (lm - center) @ rot.T + center
    yaw15, pitch15, roll15 = compute_pose_3d(rolled)
    assert roll15 == pytest.approx(15.0, abs=1e-3)
    assert yaw15 == pytest.approx(0.0, abs=1e-4)
    assert pitch15 == pytest.approx(0.0, abs=1e-4)

    # Also verify negative roll (-15 deg)
    theta_neg = math.radians(-15.0)
    rot_neg = np.array(
        [[math.cos(theta_neg), -math.sin(theta_neg)], [math.sin(theta_neg), math.cos(theta_neg)]],
        dtype=np.float32,
    )
    rolled_neg = (lm - center) @ rot_neg.T + center
    yaw_neg, pitch_neg, roll_neg = compute_pose_3d(rolled_neg)
    assert roll_neg == pytest.approx(15.0, abs=1e-3)
    assert yaw_neg == pytest.approx(0.0, abs=1e-4)
    assert pitch_neg == pytest.approx(0.0, abs=1e-4)
