"""Unit tests for IoU face tracking, best-shot selection, and recognition cooldown."""

from __future__ import annotations

import numpy as np
import pytest

from ha_vision_engine.contracts import Match, VisionSettings
from ha_vision_engine.vision.bestshot import BestShotSelector, RecognitionCooldown
from ha_vision_engine.vision.geometry import compute_iou, l2_normalize
from ha_vision_engine.vision.protocols import FaceDetection
from tests.vision.fakes import make_sharp_face_image, make_unit_embedding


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

    # Frame 5 (t=2.1): window elapsed (>= 2.0s) and blurry again -> Frame 4 is NOT bracketed
    # because motion(4->5) spikes, so bracket-confirmed Frame 3 (t=1.5) wins!
    img5, bbox5, lm5 = make_sharp_face_image(face_center=(165, 120), face_size=120, blur_ksize=19)
    ready = selector.process_frame(img5, [FaceDetection(bbox5, 0.95, lm5)], ts=2.1)

    assert len(ready) == 1
    winner = ready[0]
    assert winner.ts == 1.5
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
    # Duplicate with same, lower, or trivial (< +0.05) score bump within 30s is suppressed
    assert cooldown.should_emit("lab", Match("maxuel", 0.62), ts=110.0) is False
    assert cooldown.should_emit("lab", Match("maxuel", 0.55), ts=115.0) is False
    assert cooldown.should_emit("lab", Match("maxuel", 0.66), ts=118.0) is False
    # Meaningful confidence improvement (>= +0.05) within cooldown IS allowed
    assert cooldown.should_emit("lab", Match("maxuel", 0.67), ts=119.0) is True
    assert cooldown.should_emit("lab", Match("maxuel", 0.78), ts=120.0) is True
    # Same score on a different camera IS allowed
    assert cooldown.should_emit("cozinha", Match("maxuel", 0.62), ts=121.0) is True
    # After cooldown expires on original camera, emits again
    assert cooldown.should_emit("lab", Match("maxuel", 0.60), ts=155.0) is True
    # Unknown faces without embedding are not suppressed by known-person cooldown
    assert cooldown.should_emit("lab", Match(None, 0.30), ts=156.0) is True
    # clear() resets all camera cooldowns immediately
    assert cooldown.should_emit("lab", Match("maxuel", 0.60), ts=157.0) is False
    cooldown.clear()
    assert cooldown.should_emit("lab", Match("maxuel", 0.60), ts=157.5) is True


def test_bracketed_stillness_selects_middle_frame_and_rejects_unbracketed() -> None:
    settings = VisionSettings(
        min_face_size=80,
        min_sharpness=80.0,
        max_motion=0.05,
        best_shot_window_s=10.0,
    )
    img_still, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120, seed=7)
    img_moved, bbox_m, lm_m = make_sharp_face_image(face_center=(175, 120), face_size=120, seed=7)

    # 1. Single-frame track NEVER emits, even on stale expiry or flush_all
    sel_single = BestShotSelector(settings, require_bracket=True, stale_timeout_s=1.0)
    assert sel_single.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_single.process_frame(img_still, [], ts=2.0) == []
    assert sel_single.flush_all() == []

    # 2. 2-frame track with require_bracket=True NEVER emits (frame t lacks t+1 confirmation)
    sel_two = BestShotSelector(settings, require_bracket=True, stale_timeout_s=1.0)
    assert sel_two.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_two.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.2) == []
    assert sel_two.flush_all() == []

    # 3. 3-frame pause: t=0.0 (still), t=0.2 (still), t=0.4 (still) -> selects middle frame t=0.2!
    sel_three = BestShotSelector(settings, require_bracket=True)
    assert sel_three.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_three.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.2) == []
    assert sel_three.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.4) == []
    flushed = sel_three.flush_all()
    assert len(flushed) == 1
    assert flushed[0].ts == 0.2
    assert flushed[0].quality.passed is True
    assert flushed[0].quality.motion == pytest.approx(0.0, abs=1e-5)

    # 4. Frame t starts moving on t+1 -> REJECTED! Neither t nor t+1 emits!
    sel_start_move = BestShotSelector(settings, require_bracket=True)
    assert sel_start_move.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_start_move.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.2) == []
    assert (
        sel_start_move.process_frame(img_moved, [FaceDetection(bbox_m, 0.95, lm_m)], ts=0.4) == []
    )
    assert sel_start_move.flush_all() == []

    # 5. require_bracket=False (identify burst): 1 frame never passes, 2 still frames emit frame #2
    sel_burst = BestShotSelector(settings, require_bracket=False)
    assert sel_burst.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_burst.flush_all() == []
    assert sel_burst.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.0) == []
    assert sel_burst.process_frame(img_still, [FaceDetection(bbox, 0.95, lm)], ts=0.2) == []
    burst_out = sel_burst.flush_all()
    assert len(burst_out) == 1
    assert burst_out[0].ts == 0.2


def test_track_association_center_distance_keeps_same_track_under_moderate_motion() -> None:
    settings = VisionSettings(max_motion=0.05, best_shot_window_s=10.0)
    selector = BestShotSelector(settings, require_bracket=False)

    # Shift by 75px on a 120px face: IoU ~ 0.23 < 0.25, center distance = 75 / 120 = 0.625 <= 0.65
    img1, bbox1, lm1 = make_sharp_face_image(face_center=(100, 120), face_size=120, seed=5)
    img2, bbox2, lm2 = make_sharp_face_image(face_center=(175, 120), face_size=120, seed=5)
    assert compute_iou(bbox1, bbox2) < 0.25

    selector.process_frame(img1, [FaceDetection(bbox1, 0.95, lm1)], ts=0.0)
    selector.process_frame(img2, [FaceDetection(bbox2, 0.95, lm2)], ts=0.2)
    # Associated to the SAME track (not shattered into 2 tracks) and rejected as moving
    assert len(selector._tracks) == 1
    assert selector.flush_all() == []


def test_unknown_face_embedding_dedup_suppresses_duplicates_unless_quality_improves() -> None:
    cooldown = RecognitionCooldown(cooldown_s=30.0)
    emb_a = make_unit_embedding(101)
    # Create a close embedding for the same unknown person (cosine ~ 0.96 >= 0.65)
    noise = make_unit_embedding(202)
    emb_a_similar = l2_normalize((0.95 * emb_a + 0.30 * noise).astype(np.float32))
    assert float(np.dot(emb_a, emb_a_similar)) >= 0.65

    # Orthogonal/unrelated unknown person (cosine < 0.65)
    emb_b = make_unit_embedding(303)
    assert abs(float(np.dot(emb_a, emb_b))) < 0.65

    unknown = Match(None, 0.20)

    # First unknown walk-by emits
    assert (
        cooldown.should_emit("lab", unknown, ts=100.0, embedding=emb_a, quality_score=0.62)
        is True
    )
    # Duplicate within cooldown with same or modestly better quality (< +0.08) is suppressed
    assert (
        cooldown.should_emit("lab", unknown, ts=105.0, embedding=emb_a_similar, quality_score=0.62)
        is False
    )
    assert (
        cooldown.should_emit("lab", unknown, ts=110.0, embedding=emb_a_similar, quality_score=0.69)
        is False
    )
    # Quality improved by >= 0.08 (0.62 + 0.08 = 0.70) IS allowed and updates stored baseline
    assert (
        cooldown.should_emit("lab", unknown, ts=112.0, embedding=emb_a_similar, quality_score=0.70)
        is True
    )
    # Subsequent shot with quality 0.75 (< 0.70 + 0.08) is suppressed
    assert (
        cooldown.should_emit("lab", unknown, ts=118.0, embedding=emb_a, quality_score=0.75)
        is False
    )
    # Different unknown person on the same camera emits
    assert (
        cooldown.should_emit("lab", unknown, ts=119.0, embedding=emb_b, quality_score=0.60)
        is True
    )
    # Same unknown person on another camera emits
    assert (
        cooldown.should_emit("cozinha", unknown, ts=120.0, embedding=emb_a, quality_score=0.60)
        is True
    )
    # After cooldown expires (112 + 30 = 142), emits again even with lower quality
    assert (
        cooldown.should_emit("lab", unknown, ts=145.0, embedding=emb_a, quality_score=0.55)
        is True
    )


def test_monotonic_interval_overrides_ntp_wall_clock_step() -> None:
    cooldown = RecognitionCooldown(cooldown_s=10.0)
    assert cooldown.should_emit("lab", Match("maxuel", 0.70), ts=1000.0, mono_ts=10.0) is True
    # Wall clock steps backward by 500s, monotonic advances by 12s -> cooldown expired!
    assert cooldown.should_emit("lab", Match("maxuel", 0.70), ts=500.0, mono_ts=22.0) is True

    settings = VisionSettings(best_shot_window_s=0.3)
    selector = BestShotSelector(settings, require_bracket=False)
    img, bbox, lm = make_sharp_face_image(face_center=(160, 120), face_size=120)
    assert selector.all_tracks_recognized is False
    assert (
        selector.process_frame(img, [FaceDetection(bbox, 0.95, lm)], ts=1000.0, mono_ts=10.0) == []
    )
    # Wall clock steps backward, monotonic advances 0.4s >= 0.3s -> still finalizes!
    ready = selector.process_frame(img, [FaceDetection(bbox, 0.95, lm)], ts=500.0, mono_ts=10.4)
    assert len(ready) == 1
    assert ready[0].ts == 500.0  # preserves wall-clock timestamp on candidate
    assert selector.all_tracks_recognized is True
