"""Trip timeline: when the truck reaches any point along a route.

Single source of truth for arrival times, shared by checkpoint ETAs and the map
animation. A stop begins where cumulative driving time first reaches the stop's
mark, and it delays every point *strictly beyond* that place. Deciding by
distance rather than by driving time keeps the timeline monotonic even when the
engine reports zero-duration segments at the stop location.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import ArrayLike, NDArray

from planner.domain.hos import DutySchedule
from planner.domain.route import DrivingRoute

FloatArray = NDArray[np.float64]


def stop_distances_m(route: DrivingRoute, schedule: DutySchedule) -> FloatArray:
    """Along-route distance at which each scheduled stop begins."""
    return np.array(
        [route.distance_m_at_drive_s(stop.at_drive_s) for stop in schedule.stops],
        dtype=np.float64,
    )


def stop_start_elapsed_s(schedule: DutySchedule) -> FloatArray:
    """Wall-clock time (since departure) at which each stop begins."""
    return schedule.elapsed_s_array([stop.at_drive_s for stop in schedule.stops])


def elapsed_at(route: DrivingRoute, schedule: DutySchedule, distances_m: ArrayLike) -> FloatArray:
    """Wall-clock seconds from departure until the truck reaches each distance."""
    distances = np.asarray(distances_m, dtype=np.float64)
    stop_time_before = np.concatenate(
        ([0.0], np.cumsum([stop.duration_s for stop in schedule.stops], dtype=np.float64))
    )
    # side="left": a stop beginning exactly at a distance has not started yet.
    stops_passed = np.searchsorted(stop_distances_m(route, schedule), distances, side="left")
    result: FloatArray = route.drive_s_at(distances) + stop_time_before[stops_passed]
    return result
