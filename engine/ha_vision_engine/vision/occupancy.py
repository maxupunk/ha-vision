"""Occupancy state machine with consecutive-frame hysteresis and off-delay."""

from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass(frozen=True)
class OccupancyUpdate:
    """Result of feeding a person-count observation into ``OccupancyTracker``."""

    occupancy: bool
    person_count: int
    changed: bool
    turned_on: bool
    turned_off: bool
    count_changed: bool


class OccupancyTracker:
    """Tracks camera person occupancy with hysteresis and debounce.

    - Turns ON after ``min_frames_on`` consecutive frames with ``person_count > 0``.
    - Turns OFF after ``off_delay_s`` seconds since the last positive detection.
    """

    def __init__(self, min_frames_on: int = 2, off_delay_s: float = 10.0) -> None:
        self._min_frames_on = max(1, int(min_frames_on))
        self._off_delay_s = max(0.0, float(off_delay_s))
        self._occupied = False
        self._person_count = 0
        self._consecutive_on = 0
        self._last_positive_ts: float | None = None

    @property
    def occupied(self) -> bool:
        return self._occupied

    @property
    def pending_on(self) -> bool:
        """True while accumulating consecutive positive frames toward ``min_frames_on``."""
        return not self._occupied and self._consecutive_on > 0

    @property
    def person_count(self) -> int:
        return self._person_count

    @property
    def last_positive_ts(self) -> float | None:
        return self._last_positive_ts

    def update_params(self, min_frames_on: int, off_delay_s: float) -> None:
        """Update hysteresis parameters without dropping current occupancy state."""
        self._min_frames_on = max(1, int(min_frames_on))
        self._off_delay_s = max(0.0, float(off_delay_s))

    def reset(self) -> None:
        """Reset occupancy state to empty."""
        self._occupied = False
        self._person_count = 0
        self._consecutive_on = 0
        self._last_positive_ts = None

    def update(
        self,
        detected_count: int,
        ts: float | None = None,
        *,
        mono_ts: float | None = None,
    ) -> OccupancyUpdate:
        """Advance state machine using ``detected_count`` observed at timestamp ``ts``."""
        now = (
            mono_ts
            if mono_ts is not None
            else (time.monotonic() if ts is None else float(ts))
        )
        count = max(0, int(detected_count))
        prev_occupied = self._occupied
        prev_count = self._person_count

        if count > 0:
            self._consecutive_on += 1
            self._last_positive_ts = now
            if not self._occupied and self._consecutive_on >= self._min_frames_on:
                self._occupied = True
            self._person_count = count if self._occupied else 0
        else:
            self._consecutive_on = 0
            if self._occupied:
                if (
                    self._last_positive_ts is None
                    or (now - self._last_positive_ts) >= self._off_delay_s
                ):
                    self._occupied = False
                    self._person_count = 0
                else:
                    # Still within off-delay debounce window: keep occupancy ON, count is 0
                    self._person_count = 0
            else:
                self._person_count = 0

        turned_on = not prev_occupied and self._occupied
        turned_off = prev_occupied and not self._occupied
        count_changed = self._person_count != prev_count
        changed = turned_on or turned_off or count_changed
        return OccupancyUpdate(
            occupancy=self._occupied,
            person_count=self._person_count,
            changed=changed,
            turned_on=turned_on,
            turned_off=turned_off,
            count_changed=count_changed,
        )
