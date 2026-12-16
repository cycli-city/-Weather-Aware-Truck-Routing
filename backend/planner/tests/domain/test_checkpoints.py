"""Checkpoint placement: mileposts, represented spans and ETAs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.domain.checkpoints import (
    DESTINATION_MERGE_DISTANCE_M,
    checkpoint_distances,
    place_checkpoints,
    span_bounds,
    total_span_m,
)
from planner.domain.geo import Path
from planner.domain.hos import NO_HOS, HosPolicy, plan_duty_schedule
from planner.domain.route import DrivingRoute, RoadSpan, RoutingEngine, VehicleProfile
from planner.domain.units import METERS_PER_MILE, miles_to_meters

DEPARTURE = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)


def miles(values: np.ndarray) -> list[float]:
    return [round(value / METERS_PER_MILE, 3) for value in values]


@pytest.mark.parametrize(
    ("total_mi", "interval_mi", "expected_mi"),
    [
        (100.0, 25.0, [0, 25, 50, 75, 100]),
        (103.0, 25.0, [0, 25, 50, 75, 100, 103]),
        (100.05, 25.0, [0, 25, 50, 75, 100, 100.05]),  # mileposts are never dropped
        (100.0000001, 25.0, [0, 25, 50, 75, 100]),  # float noise merges into the destination
        (10.0, 25.0, [0, 10]),
        (60.0, 50.0, [0, 50, 60]),
    ],
)
def test_checkpoint_distances(
    total_mi: float, interval_mi: float, expected_mi: list[float]
) -> None:
    distances = checkpoint_distances(miles_to_meters(total_mi), miles_to_meters(interval_mi))
    assert miles(distances) == pytest.approx(expected_mi)


def test_spans_tile_the_route_with_midpoint_boundaries() -> None:
    distances = np.array([0.0, 25.0, 50.0, 53.0])
    starts, ends = span_bounds(distances)

    np.testing.assert_allclose(starts, [0.0, 12.5, 37.5, 51.5])
    np.testing.assert_allclose(ends, [12.5, 37.5, 51.5, 53.0])


@given(
    st.floats(min_value=0.5, max_value=3_000.0),
    st.sampled_from([10.0, 25.0, 50.0]),
)
def test_checkpoint_invariants(total_mi: float, interval_mi: float) -> None:
    total_m, interval_m = miles_to_meters(total_mi), miles_to_meters(interval_mi)
    distances = checkpoint_distances(total_m, interval_m)
    starts, ends = span_bounds(distances)

    assert distances[0] == 0.0
    assert distances[-1] == total_m
    assert np.all(np.diff(distances) > 0.0)
    # Never sparser than requested (up to the 1 m float-noise merge).
    assert np.all(np.diff(distances) <= interval_m + DESTINATION_MERGE_DISTANCE_M)
    assert np.sum(ends - starts) == pytest.approx(total_m)


def straight_route(total_mi: float, *, speed_mph: float = 60.0) -> DrivingRoute:
    total_m = miles_to_meters(total_mi)
    lon = np.linspace(-100.0, -100.0 + total_m / 111_195.0, 200)
    path = Path(np.zeros(200), lon).scaled_to(total_m)
    cum_drive_s = path.cum_m / (speed_mph * METERS_PER_MILE / 3600.0)
    return DrivingRoute(
        path=path,
        cum_drive_s=cum_drive_s,
        engine=RoutingEngine.VALHALLA,
        profile=VehicleProfile.TRUCK,
        roads=(RoadSpan(0.0, total_m, "I-80"),),
    )


def test_etas_follow_the_drive_time_profile() -> None:
    route = straight_route(120.0)
    schedule = plan_duty_schedule(route.drive_s, NO_HOS)
    checkpoints = place_checkpoints(
        route, interval_m=miles_to_meters(25), departure=DEPARTURE, schedule=schedule
    )

    assert [cp.index for cp in checkpoints] == list(range(6))
    assert checkpoints[1].eta == DEPARTURE + timedelta(minutes=25)  # 25 mi at 60 mph
    assert checkpoints[-1].eta == DEPARTURE + timedelta(hours=2)
    assert checkpoints[2].road == "I-80"
    assert total_span_m(checkpoints) == pytest.approx(route.distance_m)


def test_etas_include_hours_of_service_stops() -> None:
    route = straight_route(600.0)  # 10 h of driving at 60 mph
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())
    checkpoints = place_checkpoints(
        route, interval_m=miles_to_meters(50), departure=DEPARTURE, schedule=schedule
    )

    at_500_mi = next(cp for cp in checkpoints if round(cp.distance_m / METERS_PER_MILE) == 500)
    # 500 mi = 8 h 20 min of driving; the 30-min break was taken at 8 h.
    assert at_500_mi.eta == DEPARTURE + timedelta(hours=8, minutes=50)
    assert checkpoints[-1].eta == DEPARTURE + timedelta(hours=10, minutes=30)


def test_naive_departure_is_rejected() -> None:
    route = straight_route(10.0)
    with pytest.raises(ValueError, match="timezone"):
        place_checkpoints(
            route,
            interval_m=miles_to_meters(10),
            departure=datetime(2026, 12, 16),  # noqa: DTZ001
            schedule=plan_duty_schedule(route.drive_s, NO_HOS),
        )
