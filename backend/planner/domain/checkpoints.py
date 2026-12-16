"""Checkpoints: where along a route the forecast is sampled, and when.

Checkpoints sit at mileposts 0, N, 2N, … (N = 10, 25 or 50 miles) plus the
destination, so both departure and arrival weather are assessed and consecutive
checkpoints are never more than N miles apart. Each checkpoint *represents* the
stretch of road closer to it than to any other checkpoint: from the midpoint
with its predecessor to the midpoint with its successor. Those spans tile the
route exactly, so "Severe miles" is the summed span length of Severe
checkpoints, and route totals always add up to the route's length.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
from numpy.typing import NDArray

from planner.domain.geo import LatLon
from planner.domain.hos import DutySchedule
from planner.domain.route import DrivingRoute
from planner.domain.timeline import elapsed_at

FloatArray = NDArray[np.float64]

# A milepost closer than this to the destination is floating-point noise (the
# route length is an exact multiple of the interval) and is merged into it.
# Mileposts are otherwise never dropped, so the spacing never exceeds N miles.
DESTINATION_MERGE_DISTANCE_M = 1.0


@dataclass(frozen=True, slots=True)
class Checkpoint:
    index: int
    distance_m: float
    position: LatLon
    drive_s: float
    elapsed_s: float
    eta: datetime
    span_start_m: float
    span_end_m: float
    road: str | None

    @property
    def span_m(self) -> float:
        """Length of road this checkpoint's weather is taken to represent."""
        return self.span_end_m - self.span_start_m


def checkpoint_distances(total_m: float, interval_m: float) -> FloatArray:
    """Mileposts ``0, N, 2N, …`` strictly before the end, followed by the end itself."""
    if total_m <= 0.0 or interval_m <= 0.0:
        raise ValueError("Route length and interval must be positive.")
    mileposts = np.arange(0.0, total_m, interval_m)
    if mileposts.size > 1 and total_m - mileposts[-1] < DESTINATION_MERGE_DISTANCE_M:
        mileposts = mileposts[:-1]
    return np.append(mileposts, total_m)


def span_bounds(distances_m: FloatArray) -> tuple[FloatArray, FloatArray]:
    """Start/end of the road span each checkpoint represents (midpoint tiling)."""
    midpoints = (distances_m[:-1] + distances_m[1:]) / 2.0
    starts = np.concatenate(([distances_m[0]], midpoints))
    ends = np.concatenate((midpoints, [distances_m[-1]]))
    return starts, ends


def place_checkpoints(
    route: DrivingRoute,
    *,
    interval_m: float,
    departure: datetime,
    schedule: DutySchedule,
) -> tuple[Checkpoint, ...]:
    """Place checkpoints along ``route`` with ETAs for a ``departure`` (UTC-aware)."""
    if departure.tzinfo is None:
        raise ValueError("departure must be timezone-aware.")
    distances = checkpoint_distances(route.distance_m, interval_m)
    lat, lon = route.path.positions_at(distances)
    drive = route.drive_s_at(distances)
    elapsed = elapsed_at(route, schedule, distances)
    starts, ends = span_bounds(distances)
    return tuple(
        Checkpoint(
            index=index,
            distance_m=float(distances[index]),
            position=LatLon(float(lat[index]), float(lon[index])),
            drive_s=float(drive[index]),
            elapsed_s=float(elapsed[index]),
            eta=departure + timedelta(seconds=round(float(elapsed[index]))),
            span_start_m=float(starts[index]),
            span_end_m=float(ends[index]),
            road=route.road_at(float(distances[index])),
        )
        for index in range(distances.size)
    )


def total_span_m(checkpoints: Sequence[Checkpoint]) -> float:
    return sum(checkpoint.span_m for checkpoint in checkpoints)
