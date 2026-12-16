"""DrivingRoute: drive-time profile queries, road lookup and speed limiting."""

from __future__ import annotations

import numpy as np
import pytest

from planner.domain.geo import Path
from planner.domain.route import DrivingRoute, RoadSpan, RoutingEngine, VehicleProfile


def make_route(cum_drive_s: list[float], roads: tuple[RoadSpan, ...] = ()) -> DrivingRoute:
    # Four vertices 1 km apart (cumulative distances given explicitly).
    path = Path([0.0, 0.0, 0.0, 0.0], [0.0, 0.01, 0.02, 0.03], [0.0, 1000.0, 2000.0, 3000.0])
    return DrivingRoute(
        path=path,
        cum_drive_s=np.array(cum_drive_s),
        engine=RoutingEngine.VALHALLA,
        profile=VehicleProfile.TRUCK,
        roads=roads,
    )


def test_drive_time_is_interpolated_by_distance() -> None:
    route = make_route([0.0, 60.0, 60.0, 180.0])

    assert route.drive_s == 180.0
    np.testing.assert_allclose(
        route.drive_s_at([0.0, 500.0, 1500.0, 2500.0, 9999.0]), [0, 30, 60, 120, 180]
    )


def test_distance_at_drive_time_inverts_the_profile_across_flat_segments() -> None:
    route = make_route([0.0, 60.0, 60.0, 180.0])

    assert route.distance_m_at_drive_s(0.0) == 0.0
    assert route.distance_m_at_drive_s(30.0) == pytest.approx(500.0)
    assert route.distance_m_at_drive_s(60.0) == pytest.approx(1000.0)
    assert route.distance_m_at_drive_s(120.0) == pytest.approx(2500.0)
    assert route.distance_m_at_drive_s(500.0) == 3000.0


def test_road_lookup_handles_gaps_and_boundaries() -> None:
    roads = (RoadSpan(0.0, 1000.0, "Main St"), RoadSpan(1500.0, 3000.0, "I-80"))
    route = make_route([0.0, 60.0, 120.0, 180.0], roads)

    assert route.road_at(0.0) == "Main St"
    assert route.road_at(1000.0) == "Main St"
    assert route.road_at(1200.0) is None
    assert route.road_at(2999.0) == "I-80"


def test_speed_limit_only_slows_fast_segments() -> None:
    # Segment speeds: 1000 m/10 s = 100 m/s (too fast), 1000 m/100 s, 1000 m/50 s.
    route = make_route([0.0, 10.0, 110.0, 160.0])
    limited = route.with_speed_limit(25.0)  # 25 m/s ≈ 56 mph

    np.testing.assert_allclose(np.diff(limited.cum_drive_s), [40.0, 100.0, 50.0])
    assert limited.path is route.path


@pytest.mark.parametrize(
    ("cum_drive_s", "message"),
    [
        ([0.0, 10.0, 5.0, 20.0], "non-decreasing"),
        ([1.0, 2.0, 3.0, 4.0], "start at 0"),
        ([0.0, 1.0], "one entry"),
    ],
)
def test_invalid_profiles_are_rejected(cum_drive_s: list[float], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        make_route(cum_drive_s)
