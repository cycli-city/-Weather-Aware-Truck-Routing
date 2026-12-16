"""Forecast sampling semantics: instantaneous vs preceding-hour values."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from planner.domain.weather import HourlyForecast

START = datetime(2026, 12, 16, tzinfo=UTC)


def make_series(hours: int = 48, *, start: datetime = START) -> HourlyForecast:
    index = np.arange(hours, dtype=np.float64)
    return HourlyForecast(
        start=start,
        wind_mph=10.0 + index,  # 10, 11, 12, … (instantaneous)
        gust_mph=20.0 + index,
        rain_in=index / 100.0,  # hour-ending totals
        snow_in=np.zeros(hours),
        temperature_f=30.0 + index,
        weather_code=np.full(hours, 61.0),
    )


def test_on_the_hour_returns_stored_values() -> None:
    conditions = make_series().conditions_at(START + timedelta(hours=13))

    assert conditions is not None
    assert conditions.wind_mph == 23.0
    assert conditions.rain_in_hr == pytest.approx(0.13)
    assert conditions.temperature_f == 43.0
    assert conditions.weather_code == 61


def test_between_hours_interpolates_instant_values_and_uses_hour_ending_totals() -> None:
    conditions = make_series().conditions_at(START + timedelta(hours=13, minutes=20))

    assert conditions is not None
    # Wind: one third of the way from 13:00 (23 mph) to 14:00 (24 mph).
    assert conditions.wind_mph == pytest.approx(23.0 + 1 / 3)
    # Rain: the hour containing 13:20 is (13:00, 14:00], reported at 14:00.
    assert conditions.rain_in_hr == pytest.approx(0.14)
    assert conditions.gust_mph == 34.0


def test_series_start_uses_first_value() -> None:
    conditions = make_series().conditions_at(START)

    assert conditions is not None
    assert conditions.wind_mph == 10.0
    assert conditions.rain_in_hr == 0.0


@pytest.mark.parametrize("offset", [timedelta(seconds=-1), timedelta(hours=47, seconds=1)])
def test_outside_series_returns_none(offset: timedelta) -> None:
    assert make_series().conditions_at(START + offset) is None


def test_missing_core_value_returns_none() -> None:
    series = HourlyForecast(
        start=START,
        wind_mph=[5.0, math.nan],
        gust_mph=[5.0, 5.0],
        rain_in=[0.0, 0.0],
        snow_in=[0.0, 0.0],
        temperature_f=[30.0, 30.0],
        weather_code=[0.0, 0.0],
    )
    assert series.conditions_at(START + timedelta(minutes=30)) is None


def test_missing_optional_values_are_none() -> None:
    series = HourlyForecast(
        start=START,
        wind_mph=[5.0, 6.0],
        gust_mph=[math.nan, math.nan],
        rain_in=[0.0, 0.0],
        snow_in=[0.0, 0.0],
        temperature_f=[math.nan, math.nan],
        weather_code=[math.nan, math.nan],
    )
    conditions = series.conditions_at(START + timedelta(minutes=30))

    assert conditions is not None
    assert (conditions.gust_mph, conditions.temperature_f, conditions.weather_code) == (
        None,
        None,
        None,
    )


def test_hourly_values_match_point_sampling() -> None:
    series = make_series()
    first = START + timedelta(hours=5)
    values = series.hourly_values(first, 10)

    assert values is not None
    for hour in range(10):
        conditions = series.conditions_at(first + timedelta(hours=hour))
        assert conditions is not None
        assert values.wind_mph[hour] == conditions.wind_mph
        assert values.rain_in_hr[hour] == conditions.rain_in_hr


def test_hourly_values_outside_series_is_none() -> None:
    assert make_series().hourly_values(START + timedelta(hours=40), 10) is None


def test_split_and_concatenate_round_trip() -> None:
    series = make_series(72)
    days = series.split_by_day()

    assert [day for day, _ in days] == [START + timedelta(days=offset) for offset in range(3)]
    rebuilt = HourlyForecast.concatenate([part for _, part in days])
    probe = START + timedelta(hours=50, minutes=45)
    assert rebuilt.conditions_at(probe) == series.conditions_at(probe)


def test_concatenate_requires_contiguous_parts() -> None:
    first = make_series(24)
    third = make_series(24, start=START + timedelta(days=2))
    with pytest.raises(ValueError, match="contiguous"):
        HourlyForecast.concatenate([first, third])


@pytest.mark.parametrize(
    "start",
    [datetime(2026, 12, 16, 0, 30, tzinfo=UTC), datetime(2026, 12, 16)],  # noqa: DTZ001
)
def test_start_must_be_utc_and_on_the_hour(start: datetime) -> None:
    with pytest.raises(ValueError, match="start"):
        make_series(start=start)
