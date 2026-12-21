"""Lightweight downscaled grayscale motion prefilter with heartbeat support."""

from __future__ import annotations

import time

import cv2
import numpy as np
from numpy.typing import NDArray


class MotionPrefilter:
    """Decides whether a frame warrants running person-detection inference.

    Computes normalized mean absolute pixel difference on a downscaled blurred
    grayscale copy of the frame. Inference is triggered when:
    - This is the first observed frame;
    - The camera is currently occupied (so departures are noticed promptly);
    - Motion score meets or exceeds ``motion_threshold``; or
    - At least ``heartbeat_s`` seconds have elapsed since the last inference.
    """

    def __init__(
        self,
        motion_threshold: float = 0.02,
        heartbeat_s: float = 5.0,
        downscale_width: int = 160,
        downscale_height: int = 90,
    ) -> None:
        self._motion_threshold = float(motion_threshold)
        self._heartbeat_s = float(heartbeat_s)
        self._size = (int(downscale_width), int(downscale_height))
        self._prev_gray: NDArray[np.float32] | None = None
        self._last_infer_ts: float | None = None

    def update_params(self, motion_threshold: float, heartbeat_s: float) -> None:
        """Update runtime thresholds without losing motion history."""
        self._motion_threshold = float(motion_threshold)
        self._heartbeat_s = float(heartbeat_s)

    def reset(self) -> None:
        """Clear previous frame and heartbeat state."""
        self._prev_gray = None
        self._last_infer_ts = None

    def _preprocess(self, frame_bgr: NDArray[np.uint8]) -> NDArray[np.float32]:
        small = cv2.resize(frame_bgr, self._size, interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        blurred = cv2.GaussianBlur(gray, (5, 5), 0)
        return blurred.astype(np.float32) / 255.0

    def compute_motion(self, frame_bgr: NDArray[np.uint8]) -> float:
        """Return motion level in ``[0.0, 1.0]`` against the previous frame and update state."""
        curr = self._preprocess(frame_bgr)
        if self._prev_gray is None:
            self._prev_gray = curr
            return 1.0
        diff = float(np.mean(np.abs(curr - self._prev_gray)))
        self._prev_gray = curr
        return diff

    def should_infer(
        self,
        frame_bgr: NDArray[np.uint8],
        ts: float | None = None,
        *,
        is_occupied: bool,
        mono_ts: float | None = None,
    ) -> tuple[bool, float]:
        """Return ``(run_inference, motion_level)`` and record heartbeat timestamp if True."""
        now = (
            mono_ts
            if mono_ts is not None
            else (time.monotonic() if ts is None else float(ts))
        )
        motion = self.compute_motion(frame_bgr)
        if is_occupied:
            self._last_infer_ts = now
            return True, motion
        if self._last_infer_ts is None:
            self._last_infer_ts = now
            return True, motion
        if motion >= self._motion_threshold:
            self._last_infer_ts = now
            return True, motion
        if (now - self._last_infer_ts) >= self._heartbeat_s:
            self._last_infer_ts = now
            return True, motion
        return False, motion
