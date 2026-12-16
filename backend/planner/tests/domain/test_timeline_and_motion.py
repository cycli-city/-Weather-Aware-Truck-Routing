"""Trip timeline and motion profile: stops, monotonicity and consistency with ETAs."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from planner.domain.checkpoints import place_checkpoints
from planner.domain.geo import Path
from planner.domain.hos import NO_HOS, HosPolicy, plan_duty_schedule
from planner.domain.motion import build_motion_profile
from planner.domain.route import DrivingRoute, RoutingEngine, VehicleProfile
from planner.domain.timeline import elapsed_at, stop_distances_m, stop_start_elapsed_s
from planner.domain.units import METERS_PER_MILE
from planner.tests.factories import make_route

HOUR = 3600.0
DEPARTURE = datetime(2026, 12, 16, 6, tzinfo=UTC)


def long_route() -> DrivingRoute:
    """~780 miles due west at 60 mph: 13 h of driving, so one break and one rest."""
    return make_route([(40.0, -80.0), (40.0, -95.0)], speed_mph=60.0)


def test_elapsed_time_counts_a_stop_only_past_its_location() -> None:
    route = long_route()
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())
    break_m, rest_m = stop_distances_m(route, schedule)

    assert break_m == pytest.approx(8 * 60 * METERS_PER_MILE, rel=1e-3)
    before, at, after = elapsed_at(route, schedule, [break_m - 1.0, break_m, break_m + 1.0])
    assert at == pytest.approx(8 * HOUR, rel=1e-6)
    assert after - at == pytest.approx(0.5 * HOUR, abs=1.0)
    assert at - before < 1.0
    assert elapsed_at(route, schedule, [rest_m + 1.0])[0] == pytest.approx(
        11 * HOUR + 0.5 * HOUR + 10 * HOUR, abs=1.0
    )


def test_stop_start_times_match_the_timeline() -> None:
    route = long_route()
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())

    np.testing.assert_allclose(
        stop_start_elapsed_s(schedule),
        elapsed_at(route, schedule, stop_distances_m(route, schedule)),
    )


def test_timeline_stays_monotonic_across_zero_duration_segments() -> None:
    # A zero-duration run exactly where the 8-hour break begins.
    path = Path([0.0] * 5, [0.0, 1.0, 2.0, 3.0, 4.0], [0.0, 1e5, 2e5, 3e5, 4e5])
    route = DrivingRoute(
        path=path,
        cum_drive_s=np.array([0.0, 8 * HOUR, 8 * HOUR, 8 * HOUR, 9 * HOUR]),
        engine=RoutingEngine.OSRM,
        profile=VehicleProfile.CAR,
    )
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())
    elapsed = elapsed_at(route, schedule, path.cum_m)

    assert np.all(np.diff(elapsed) >= 0)
    assert elapsed[2] == pytest.approx(8.5 * HOUR)  # beyond the break location
    profile = build_motion_profile(route, schedule)
    assert np.all(np.diff(profile.elapsed_s) >= 0)
    assert np.all(np.diff(profile.distance_m) >= 0)


def test_motion_profile_pauses_the_truck_during_stops() -> None:
    route = long_route()
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())
    profile = build_motion_profile(route, schedule)
    rest_m = stop_distances_m(route, schedule)[1]

    # Two hours into the 10-hour rest the truck has not moved.
    assert profile.distance_at(11.5 * HOUR + 2 * HOUR) == pytest.approx(rest_m)
    assert profile.distance_at(11.5 * HOUR + 9.9 * HOUR) == pytest.approx(rest_m)
    assert profile.distance_at(schedule.total_elapsed_s) == pytest.approx(route.distance_m)
    assert profile.lat.size < len(route.path)  # straight line simplifies away


def test_animated_truck_reaches_each_checkpoint_at_its_eta() -> None:
    route = long_route()
    schedule = plan_duty_schedule(route.drive_s, HosPolicy())
    profile = build_motion_profile(route, schedule)
    checkpoints = place_checkpoints(
        route, interval_m=25 * METERS_PER_MILE, departure=DEPARTURE, schedule=schedule
    )

    for checkpoint in checkpoints:
        elapsed = (checkpoint.eta - DEPARTURE) / timedelta(seconds=1)
        assert profile.distance_at(elapsed) == pytest.approx(checkpoint.distance_m, abs=40.0)


def test_without_hos_the_profile_is_pure_driving_time() -> None:
    route = make_route([(40.0, -80.0), (40.0, -82.0)])
    profile = build_motion_profile(route, plan_duty_schedule(route.drive_s, NO_HOS))

    assert profile.elapsed_s[-1] == pytest.approx(route.drive_s)
    assert profile.elapsed_s[0] == 0.0
