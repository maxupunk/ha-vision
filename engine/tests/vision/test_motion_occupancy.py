"""Unit tests for motion prefilter + heartbeat and occupancy hysteresis."""

from __future__ import annotations

import numpy as np

from ha_vision_engine.vision.motion import MotionPrefilter
from ha_vision_engine.vision.occupancy import OccupancyTracker


def test_motion_prefilter_skips_static_and_triggers_on_motion_heartbeat_occupied() -> None:
    prefilter = MotionPrefilter(motion_threshold=0.02, heartbeat_s=5.0)
    static_frame = np.full((180, 320, 3), 100, dtype=np.uint8)
    moved_frame = np.full((180, 320, 3), 180, dtype=np.uint8)

    # First frame always triggers
    run0, _ = prefilter.should_infer(static_frame, ts=0.0, is_occupied=False)
    assert run0 is True

    # Identical frame within heartbeat is skipped
    run1, motion1 = prefilter.should_infer(static_frame, ts=1.0, is_occupied=False)
    assert run1 is False
    assert motion1 < 0.02

    # Heartbeat triggers at t=5.0 even with zero motion
    run2, _ = prefilter.should_infer(static_frame, ts=5.0, is_occupied=False)
    assert run2 is True

    # Immediately after heartbeat, static frame is skipped again
    run3, _ = prefilter.should_infer(static_frame, ts=6.0, is_occupied=False)
    assert run3 is False

    # Significant pixel change triggers immediately
    run4, motion4 = prefilter.should_infer(moved_frame, ts=6.5, is_occupied=False)
    assert run4 is True
    assert motion4 >= 0.02

    # While occupied, even identical static frames always run inference
    run5, _ = prefilter.should_infer(moved_frame, ts=7.0, is_occupied=True)
    assert run5 is True


def test_occupancy_hysteresis_min_frames_on_and_off_delay() -> None:
    tracker = OccupancyTracker(min_frames_on=2, off_delay_s=10.0)

    # Single positive frame is not enough to turn ON
    u1 = tracker.update(1, ts=1.0)
    assert u1.occupancy is False
    assert u1.turned_on is False
    assert u1.changed is False

    # False-positive glitch resets consecutive counter
    u2 = tracker.update(0, ts=2.0)
    assert u2.occupancy is False

    # Two consecutive positive frames turn occupancy ON
    u3 = tracker.update(1, ts=3.0)
    assert u3.occupancy is False
    u4 = tracker.update(2, ts=4.0)
    assert u4.occupancy is True
    assert u4.turned_on is True
    assert u4.person_count == 2
    assert u4.changed is True

    # Zero detections during off_delay window keeps occupancy ON
    u5 = tracker.update(0, ts=10.0)
    assert u5.occupancy is True
    assert u5.turned_off is False
    assert u5.person_count == 0

    # Positive detection resets off_delay timer
    u6 = tracker.update(1, ts=12.0)
    assert u6.occupancy is True
    assert u6.person_count == 1

    # Still ON at 21.9s (9.9s after last positive at 12.0s)
    u7 = tracker.update(0, ts=21.9)
    assert u7.occupancy is True

    # Turns OFF at 22.0s (10.0s after last positive at 12.0s)
    u8 = tracker.update(0, ts=22.0)
    assert u8.occupancy is False
    assert u8.turned_off is True
    assert u8.person_count == 0


def test_motion_and_occupancy_support_monotonic_timestamps_under_ntp_step() -> None:
    prefilter = MotionPrefilter(motion_threshold=0.02, heartbeat_s=5.0)
    static_frame = np.full((180, 320, 3), 100, dtype=np.uint8)
    assert prefilter.should_infer(static_frame, ts=1000.0, is_occupied=False, mono_ts=10.0)[0]
    # Wall clock jumps backward, monotonic advances +6s -> heartbeat still triggers
    assert prefilter.should_infer(static_frame, ts=500.0, is_occupied=False, mono_ts=16.0)[0]

    tracker = OccupancyTracker(min_frames_on=1, off_delay_s=5.0)
    assert tracker.update(1, ts=1000.0, mono_ts=10.0).occupancy is True
    # Wall clock jumps backward, monotonic advances +6s -> turns off cleanly
    u_off = tracker.update(0, ts=500.0, mono_ts=16.0)
    assert u_off.occupancy is False
    assert u_off.turned_off is True
