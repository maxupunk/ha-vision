"""Unit tests for IoU face tracking, best-shot selection, and recognition cooldown."""

from __future__ import annotations

from ha_vision_engine.contracts import Match, VisionSettings
from ha_vision_engine.vision.bestshot import BestShotSelector, RecognitionCooldown
from ha_vision_engine.vision.protocols import FaceDetection
from tests.vision.fakes import make_sharp_face_image


def test_best_shot_picks_still_sharp_frame_over_blurry_and_moving_frames() -> None:
    settings = VisionSettings(
        min_face_size=80,
        min_sharpness=60.0,
        max_motion=0.08,
        best_shot_window_s=2.0,
    )
    selector = BestShotSelector(settings, max_candidates=10)

    # Frame 0 (t=0.0): blurry initial frame -> rejected (blurry)
    img0, bbox0, lm0 = make_sharp_face_image(face_center=(150, 120), face_size=120, blur_ksize=19)
    assert selector.process_frame(img0, [FaceDetection(bbox0, 0.95, lm0)], ts=0.0) == []

    # Frame 1 (t=0.5): sharp, but moved fast from frame 0 -> rejected (moving)
    img1, bbox1, lm1 = make_sharp_face_image(face_center=(165, 120), face_size=120, seed=11)
    assert selector.process_frame(img1, [FaceDetection(bbox1, 0.95, lm1)], ts=0.5) == []

    # Frame 2 (t=1.0): still at (165, 120) and moderately sharp (slight blur k=5) -> passes
    img2, bbox2, lm2 = make_sharp_face_image(
        face_center=(165, 120), face_size=120, blur_ksize=5, seed=11
    )
    assert selector.process_frame(img2, [FaceDetection(bbox2, 0.95, lm2)], ts=1.0) == []

    # Frame 3 (t=1.5): razor sharp at (165, 120) -> passes with higher sharpness
    img3, bbox3, lm3 = make_sharp_face_image(
        face_center=(165, 120), face_size=120, blur_ksize=0, seed=11
    )
    assert selector.process_frame(img3, [FaceDetection(bbox3, 0.95, lm3)], ts=1.5) == []

    # Frame 4 (t=1.8): completely still (identical to frame 3) and razor sharp -> highest score!
    assert selector.process_frame(img3, [FaceDetection(bbox3, 0.95, lm3)], ts=1.8) == []

    # Frame 5 (t=2.1): window elapsed (>= 2.0s) and blurry again -> should emit Frame 4!
    img5, bbox5, lm5 = make_sharp_face_image(face_center=(165, 120), face_size=120, blur_ksize=19)
    ready = selector.process_frame(img5, [FaceDetection(bbox5, 0.95, lm5)], ts=2.1)

    assert len(ready) == 1
    winner = ready[0]
    assert winner.ts == 1.8
    assert winner.quality.passed is True
    assert winner.quality.sharpness >= settings.min_sharpness
    assert winner.quality.motion <= settings.max_motion

    # Subsequent frames on the same track must NOT re-trigger recognition (once per track)
    img5, bbox5, lm5 = make_sharp_face_image(face_center=(165, 120), face_size=120, seed=11)
    assert selector.process_frame(img5, [FaceDetection(bbox5, 0.95, lm5)], ts=2.6) == []
    assert selector.process_frame(img5, [FaceDetection(bbox5, 0.95, lm5)], ts=3.2) == []


def test_best_shot_triggers_after_max_candidates_and_rejects_all_failing_track() -> None:
    settings = VisionSettings(best_shot_window_s=10.0)
    selector = BestShotSelector(settings, max_candidates=4)

    img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    emitted = []
    for i in range(4):
        emitted.extend(
            selector.process_frame(img, [FaceDetection(bbox, 0.92, lm)], ts=float(i) * 0.2)
        )
    assert len(emitted) == 1
    assert emitted[0].quality.passed is True

    # A track where EVERY frame is blurry must emit nothing even on flush_all
    selector_blur = BestShotSelector(settings)
    blur_img, b_bbox, b_lm = make_sharp_face_image(face_size=120, blur_ksize=21)
    for i in range(5):
        assert (
            selector_blur.process_frame(blur_img, [FaceDetection(b_bbox, 0.95, b_lm)], ts=float(i))
            == []
        )
    assert selector_blur.flush_all() == []


def test_recognition_cooldown_suppresses_duplicates_unless_confidence_improves() -> None:
    cooldown = RecognitionCooldown(cooldown_s=30.0)

    # First recognition emits
    assert cooldown.should_emit("lab", Match("maxuel", 0.62), ts=100.0) is True
    # Duplicate with same or lower score within 30s is suppressed
    assert cooldown.should_emit("lab", Match("maxuel", 0.62), ts=110.0) is False
    assert cooldown.should_emit("lab", Match("maxuel", 0.55), ts=115.0) is False
    # Improved confidence within cooldown IS allowed
    assert cooldown.should_emit("lab", Match("maxuel", 0.78), ts=120.0) is True
    # Same score on a different camera IS allowed
    assert cooldown.should_emit("cozinha", Match("maxuel", 0.62), ts=121.0) is True
    # After cooldown expires on original camera, emits again
    assert cooldown.should_emit("lab", Match("maxuel", 0.60), ts=155.0) is True
    # Unknown faces are not suppressed by known-person cooldown
    assert cooldown.should_emit("lab", Match(None, 0.30), ts=156.0) is True
