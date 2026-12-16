"""Hours-of-service schedule: stop placement and drive-time → wall-clock mapping."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.domain.hos import NO_HOS, HosPolicy, StopKind, plan_duty_schedule

HOUR = 3600.0
POLICY = HosPolicy()


def test_disabled_policy_never_stops() -> None:
    schedule = plan_duty_schedule(40 * HOUR, NO_HOS)

    assert schedule.stops == ()
    assert schedule.elapsed_s(40 * HOUR) == 40 * HOUR


def test_short_trip_needs_no_stop() -> None:
    assert plan_duty_schedule(7.5 * HOUR, POLICY).stops == ()


def test_trip_ending_exactly_at_the_break_limit_needs_no_break() -> None:
    assert plan_duty_schedule(8 * HOUR, POLICY).stops == ()


def test_break_after_eight_hours_of_driving() -> None:
    schedule = plan_duty_schedule(9 * HOUR, POLICY)

    assert [(stop.kind, stop.at_drive_s) for stop in schedule.stops] == [(StopKind.BREAK, 8 * HOUR)]
    assert schedule.elapsed_s(8 * HOUR) == 8 * HOUR  # arrives, then takes the break
    assert schedule.elapsed_s(8 * HOUR + 1) == 8.5 * HOUR + 1
    assert schedule.total_elapsed_s == 9.5 * HOUR


def test_trip_ending_exactly_at_the_shift_limit_needs_no_rest() -> None:
    schedule = plan_duty_schedule(11 * HOUR, POLICY)

    assert [stop.kind for stop in schedule.stops] == [StopKind.BREAK]
    assert schedule.total_elapsed_s == 11.5 * HOUR


def test_ten_hour_rest_after_eleven_hours_of_driving() -> None:
    schedule = plan_duty_schedule(12 * HOUR, POLICY)

    assert [stop.kind for stop in schedule.stops] == [StopKind.BREAK, StopKind.REST]
    assert schedule.elapsed_s(11 * HOUR) == 11.5 * HOUR
    assert schedule.total_elapsed_s == 12 * HOUR + 0.5 * HOUR + 10 * HOUR


def test_multi_day_schedule_repeats_each_shift() -> None:
    schedule = plan_duty_schedule(30 * HOUR, POLICY)

    assert [(stop.kind, stop.at_drive_s / HOUR) for stop in schedule.stops] == [
        (StopKind.BREAK, 8.0),
        (StopKind.REST, 11.0),
        (StopKind.BREAK, 19.0),
        (StopKind.REST, 22.0),
    ]  # the third shift's break would fall at 30 h, exactly at arrival
    assert schedule.total_stop_s == 21 * HOUR
    assert schedule.total_elapsed_s == 51 * HOUR


def test_policy_rejects_break_outside_shift() -> None:
    with pytest.raises(ValueError, match="break"):
        HosPolicy(drive_before_break_s=12 * HOUR, drive_per_shift_s=11 * HOUR)


def test_negative_drive_time_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        plan_duty_schedule(-1.0, POLICY)


drive_times = st.floats(min_value=0.0, max_value=80 * HOUR, allow_nan=False)


@given(drive_times, st.lists(drive_times, min_size=1, max_size=20))
def test_vectorized_and_scalar_mappings_agree(total: float, probes: list[float]) -> None:
    schedule = plan_duty_schedule(total, POLICY)
    vectorized = schedule.elapsed_s_array(np.array(probes))
    assert vectorized.tolist() == [schedule.elapsed_s(probe) for probe in probes]


@given(drive_times, drive_times)
def test_elapsed_time_is_monotonic_and_never_shorter_than_driving(
    total: float, probe: float
) -> None:
    schedule = plan_duty_schedule(total, POLICY)
    assert schedule.elapsed_s(probe) >= probe
    assert schedule.elapsed_s(probe + 60.0) >= schedule.elapsed_s(probe) + 60.0
