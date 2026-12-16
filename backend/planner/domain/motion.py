"""Where the truck is at any moment of the trip, for map animation.

The profile is a simplified copy of the route geometry where every vertex also
carries its along-route distance and the wall-clock time (since departure) at
which the truck passes it. HOS stops appear as two vertices at the same place:
one when the stop starts, one when it ends, so interpolating position over time
holds the truck still while it rests. The profile uses the same drive-time
profile and duty schedule as the checkpoint ETAs, so the animated truck reaches
each checkpoint exactly at its ETA.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from planner.domain.hos import DutySchedule
from planner.domain.route import DrivingRoute
from planner.domain.timeline import elapsed_at, stop_distances_m, stop_start_elapsed_s

FloatArray = NDArray[np.float64]

SIMPLIFY_TOLERANCE_M = 30.0


@dataclass(frozen=True, slots=True, eq=False)
class MotionProfile:
    lat: FloatArray
    lon: FloatArray
    distance_m: FloatArray
    elapsed_s: FloatArray

    def __post_init__(self) -> None:
        sizes = {array.size for array in (self.lat, self.lon, self.distance_m, self.elapsed_s)}
        if len(sizes) != 1:
            raise ValueError("Motion profile arrays must have equal length.")
        if np.any(np.diff(self.elapsed_s) < 0) or np.any(np.diff(self.distance_m) < 0):
            raise ValueError("Motion profile must be non-decreasing in time and distance.")

    def distance_at(self, elapsed_s: float) -> float:
        """Distance travelled after ``elapsed_s`` seconds (held during stops)."""
        return float(np.interp(elapsed_s, self.elapsed_s, self.distance_m))


def build_motion_profile(
    route: DrivingRoute,
    schedule: DutySchedule,
    *,
    tolerance_m: float = SIMPLIFY_TOLERANCE_M,
) -> MotionProfile:
    keep = route.path.simplified_indices(tolerance_m)
    distance = route.path.cum_m[keep]
    lat, lon = route.path.lat[keep], route.path.lon[keep]
    elapsed = elapsed_at(route, schedule, distance)

    if schedule.stops:
        stop_distance = stop_distances_m(route, schedule)
        stop_lat, stop_lon = route.path.positions_at(stop_distance)
        stop_begin = stop_start_elapsed_s(schedule)
        stop_end = stop_begin + np.array([stop.duration_s for stop in schedule.stops])
        # Two knots per stop (arrival and departure) at the same place.
        lat = np.concatenate((lat, stop_lat, stop_lat))
        lon = np.concatenate((lon, stop_lon, stop_lon))
        distance = np.concatenate((distance, stop_distance, stop_distance))
        elapsed = np.concatenate((elapsed, stop_begin, stop_end))
        # The timeline is monotonic in both time and distance, so sorting by
        # time (ties broken by distance) restores the travel order.
        order = np.lexsort((distance, elapsed))
        lat, lon, distance, elapsed = lat[order], lon[order], distance[order], elapsed[order]

    return MotionProfile(lat=lat, lon=lon, distance_m=distance, elapsed_s=elapsed)
