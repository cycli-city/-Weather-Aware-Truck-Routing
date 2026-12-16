"""A drivable route as produced by any routing engine, normalized for the domain."""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from numpy.typing import ArrayLike, NDArray

from planner.domain.geo import Path

FloatArray = NDArray[np.float64]


class RoutingEngine(StrEnum):
    VALHALLA = "valhalla"
    OSRM = "osrm"


class VehicleProfile(StrEnum):
    TRUCK = "truck"  # the engine applied truck restrictions (weight, height, access)
    CAR = "car"  # general road network; truck speeds are applied to ETAs only


@dataclass(frozen=True, slots=True)
class RoadSpan:
    """A named stretch of road between two along-route distances (metres)."""

    start_m: float
    end_m: float
    name: str


@dataclass(frozen=True, slots=True, eq=False)
class DrivingRoute:
    """Geometry plus the driving-time profile along it.

    ``cum_drive_s[i]`` is the engine's driving time from the origin to vertex
    ``i`` of ``path``; it starts at 0 and never decreases.
    """

    path: Path
    cum_drive_s: FloatArray
    engine: RoutingEngine
    profile: VehicleProfile
    roads: tuple[RoadSpan, ...] = ()
    has_tolls: bool | None = None
    has_ferry: bool | None = None
    _road_starts: list[float] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        drive = np.array(self.cum_drive_s, dtype=np.float64)
        if drive.shape != (len(self.path),):
            raise ValueError("cum_drive_s must have one entry per path vertex.")
        if drive[0] != 0.0 or np.any(np.diff(drive) < 0.0) or not np.all(np.isfinite(drive)):
            raise ValueError("cum_drive_s must start at 0 and be finite and non-decreasing.")
        drive.flags.writeable = False
        object.__setattr__(self, "cum_drive_s", drive)
        object.__setattr__(self, "_road_starts", [span.start_m for span in self.roads])

    @property
    def distance_m(self) -> float:
        return self.path.length_m

    @property
    def drive_s(self) -> float:
        return float(self.cum_drive_s[-1])

    def drive_s_at(self, distances_m: ArrayLike) -> FloatArray:
        """Cumulative driving time at the given along-route distances."""
        distances = np.clip(np.asarray(distances_m, dtype=np.float64), 0.0, self.distance_m)
        result: FloatArray = np.interp(distances, self.path.cum_m, self.cum_drive_s)
        return result

    def distance_m_at_drive_s(self, drive_s: float) -> float:
        """Along-route distance reached after ``drive_s`` seconds of driving."""
        if drive_s <= 0.0:
            return 0.0
        if drive_s >= self.drive_s:
            return self.distance_m
        # First vertex whose time is >= drive_s; the segment before it has a
        # strictly positive duration because its start time is < drive_s.
        upper = int(np.searchsorted(self.cum_drive_s, drive_s, side="left"))
        t0, t1 = self.cum_drive_s[upper - 1], self.cum_drive_s[upper]
        d0, d1 = self.path.cum_m[upper - 1], self.path.cum_m[upper]
        return float(d0 + (d1 - d0) * (drive_s - t0) / (t1 - t0))

    def road_at(self, distance_m: float) -> str | None:
        """Name of the road at ``distance_m``, if the engine named it."""
        index = bisect_right(self._road_starts, distance_m) - 1
        if index < 0:
            return None
        span = self.roads[index]
        return span.name if distance_m <= span.end_m else None

    def with_speed_limit(self, max_speed_mps: float) -> DrivingRoute:
        """Return a copy whose segment speeds never exceed ``max_speed_mps``.

        Models a fleet speed governor: car-oriented engine speeds are clamped
        segment by segment, which only ever lengthens drive time. Route geometry
        (and thus the engine's route choice) is unchanged.
        """
        if max_speed_mps <= 0.0:
            raise ValueError("max_speed_mps must be positive.")
        segment_m = np.diff(self.path.cum_m)
        segment_s = np.maximum(np.diff(self.cum_drive_s), segment_m / max_speed_mps)
        return DrivingRoute(
            path=self.path,
            cum_drive_s=np.concatenate(([0.0], np.cumsum(segment_s))),
            engine=self.engine,
            profile=self.profile,
            roads=self.roads,
            has_tolls=self.has_tolls,
            has_ferry=self.has_ferry,
        )
