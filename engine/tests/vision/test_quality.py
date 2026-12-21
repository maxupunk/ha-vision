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
    compute_pose,
    compute_sharpness,
    evaluate_face_quality,
    to_grayscale,
)
from tests.vision.fakes import make_sharp_face_image, make_unit_embedding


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
    assert quality.roll <= settings.max_roll_deg
    assert quality.motion == 0.0
    assert 0.5 < quality.score <= 1.0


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

    # Initial frame without prior reference should score lower than confirmed still frame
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
    assert q_initial.passed is True
    assert q_still.score > q_initial.score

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
