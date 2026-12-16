"""Test factories for domain objects."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

from planner.domain.geo import Path
from planner.domain.route import DrivingRoute, RoadSpan, RoutingEngine, VehicleProfile
from planner.domain.units import METERS_PER_SECOND_PER_MPH


def make_route(
    points: Sequence[tuple[float, float]],
    *,
    speed_mph: float = 60.0,
    densify_to: int = 400,
    road: str | None = "I-80",
    engine: RoutingEngine = RoutingEngine.VALHALLA,
) -> DrivingRoute:
    """A route through ``points`` (lat, lon), densified and driven at a constant speed."""
    coarse = Path.from_points(points)
    path = coarse.resampled(max(coarse.length_m / densify_to, 1.0))
    cum_drive_s = path.cum_m / (speed_mph * METERS_PER_SECOND_PER_MPH)
    return DrivingRoute(
        path=path,
        cum_drive_s=np.asarray(cum_drive_s),
        engine=engine,
        profile=VehicleProfile.TRUCK if engine is RoutingEngine.VALHALLA else VehicleProfile.CAR,
        roads=(RoadSpan(0.0, path.length_m, road),) if road else (),
    )
