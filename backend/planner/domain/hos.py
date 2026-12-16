"""Hours-of-service (HOS) duty schedule for estimating real-world arrival times.

A truck cannot drive a 30-hour route in 30 hours: FMCSA rules for
property-carrying drivers require a 30-minute break after 8 cumulative hours of
driving and cap driving at 11 hours before a 10-hour off-duty reset. Because the
forecast is sampled at each checkpoint's ETA, ignoring these stops would sample
the wrong forecast hour for most of a long-haul trip.

Simplifying assumptions (documented in the README):

* The driver starts fresh (full 11/14-hour clocks, enough 70-hour cycle time).
* Stops happen exactly when a limit is reached, wherever the truck is.
* The 14-hour window never binds: 11 h driving + 0.5 h break < 14 h.
* No loading, fuelling or traffic delay is modelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
from numpy.typing import ArrayLike, NDArray

from planner.domain.units import SECONDS_PER_HOUR

FloatArray = NDArray[np.float64]


class StopKind(StrEnum):
    BREAK = "break"  # 30-minute break after 8 hours of driving
    REST = "rest"  # 10-hour off-duty reset after 11 hours of driving


@dataclass(frozen=True, slots=True)
class HosPolicy:
    enabled: bool = True
    drive_before_break_s: float = 8 * SECONDS_PER_HOUR
    break_s: float = 0.5 * SECONDS_PER_HOUR
    drive_per_shift_s: float = 11 * SECONDS_PER_HOUR
    rest_s: float = 10 * SECONDS_PER_HOUR

    def __post_init__(self) -> None:
        if not 0 < self.drive_before_break_s < self.drive_per_shift_s:
            raise ValueError("The break must fall strictly inside the driving shift.")
        if self.break_s < 0 or self.rest_s < 0:
            raise ValueError("Stop durations must be non-negative.")


NO_HOS = HosPolicy(enabled=False)


@dataclass(frozen=True, slots=True)
class DutyStop:
    """A stop that begins once the truck has driven ``at_drive_s`` seconds in total."""

    kind: StopKind
    at_drive_s: float
    duration_s: float


@dataclass(frozen=True, slots=True)
class DutySchedule:
    """Maps cumulative driving time to wall-clock time elapsed since departure."""

    stops: tuple[DutyStop, ...]
    total_drive_s: float

    def elapsed_s(self, drive_s: float) -> float:
        """Wall-clock seconds from departure until the truck has driven ``drive_s``.

        A stop scheduled exactly at ``drive_s`` has not started yet: the truck
        reaches that point and then stops, so its ETA there excludes the stop.
        """
        return float(self.elapsed_s_array(np.asarray([drive_s]))[0])

    def elapsed_s_array(self, drive_s: ArrayLike) -> FloatArray:
        """Vectorized :meth:`elapsed_s` for many cumulative driving times at once."""
        drive = np.asarray(drive_s, dtype=np.float64)
        if np.any(drive < 0):
            raise ValueError("drive_s must be non-negative.")
        marks = np.array([stop.at_drive_s for stop in self.stops], dtype=np.float64)
        stop_time_before = np.concatenate(
            ([0.0], np.cumsum([stop.duration_s for stop in self.stops], dtype=np.float64))
        )
        # side="left" counts only stops whose mark is strictly before `drive`.
        stops_before = np.searchsorted(marks, drive, side="left")
        elapsed: FloatArray = drive + stop_time_before[stops_before]
        return elapsed

    @property
    def total_elapsed_s(self) -> float:
        return self.elapsed_s(self.total_drive_s)

    @property
    def total_stop_s(self) -> float:
        return sum(stop.duration_s for stop in self.stops)


def plan_duty_schedule(total_drive_s: float, policy: HosPolicy) -> DutySchedule:
    """Schedule HOS stops for a trip with ``total_drive_s`` seconds of driving.

    A stop is only needed when driving continues *after* its limit, so a trip
    that ends exactly at a limit has no stop there.
    """
    if total_drive_s < 0:
        raise ValueError("total_drive_s must be non-negative.")
    if not policy.enabled:
        return DutySchedule(stops=(), total_drive_s=total_drive_s)

    stops: list[DutyStop] = []
    shift_start_s = 0.0
    while True:
        break_at = shift_start_s + policy.drive_before_break_s
        if break_at >= total_drive_s:
            break
        stops.append(DutyStop(StopKind.BREAK, break_at, policy.break_s))

        rest_at = shift_start_s + policy.drive_per_shift_s
        if rest_at >= total_drive_s:
            break
        stops.append(DutyStop(StopKind.REST, rest_at, policy.rest_s))
        shift_start_s = rest_at
    return DutySchedule(stops=tuple(stops), total_drive_s=total_drive_s)
