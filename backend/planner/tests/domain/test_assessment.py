"""Route risk profile: span-weighted miles per level and average risk."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from planner.domain.assessment import assess_checkpoint, summarize_risk
from planner.domain.checkpoints import Checkpoint
from planner.domain.geo import LatLon
from planner.domain.risk import RiskLevel
from planner.domain.units import miles_to_meters
from planner.domain.weather import WeatherConditions

ETA = datetime(2026, 12, 16, 12, tzinfo=UTC)


def checkpoint(index: int, span_start_mi: float, span_end_mi: float) -> Checkpoint:
    return Checkpoint(
        index=index,
        distance_m=miles_to_meters(span_start_mi),
        position=LatLon(40.0, -100.0),
        drive_s=0.0,
        elapsed_s=0.0,
        eta=ETA,
        span_start_m=miles_to_meters(span_start_mi),
        span_end_m=miles_to_meters(span_end_mi),
        road=None,
    )


def weather(*, wind: float = 5.0, rain: float = 0.0, snow: float = 0.0) -> WeatherConditions:
    return WeatherConditions(
        wind_mph=wind,
        gust_mph=None,
        rain_in_hr=rain,
        snow_in_hr=snow,
        temperature_f=None,
        weather_code=None,
    )


def test_miles_and_average_are_weighted_by_represented_span() -> None:
    items = [
        assess_checkpoint(checkpoint(0, 0, 10), weather(), load_lb=0, forecast_point=None),
        assess_checkpoint(checkpoint(1, 10, 40), weather(rain=0.3), load_lb=0, forecast_point=None),
        assess_checkpoint(checkpoint(2, 40, 50), weather(wind=47), load_lb=0, forecast_point=None),
    ]
    profile = summarize_risk(items)

    assert profile.miles(RiskLevel.LOW) == pytest.approx(10.0)
    assert profile.miles(RiskLevel.HIGH) == pytest.approx(30.0)
    assert profile.miles(RiskLevel.SEVERE) == pytest.approx(10.0)
    assert profile.miles(RiskLevel.NO_TRAVEL) == 0.0
    # (10·0 + 30·2 + 10·3) / 50 = 1.8
    assert profile.average_score == pytest.approx(1.8)
    assert profile.max_level is RiskLevel.SEVERE
    assert profile.unknown_miles == 0.0


def test_load_weight_flows_into_checkpoint_risk() -> None:
    light = assess_checkpoint(
        checkpoint(0, 0, 10), weather(wind=47), load_lb=20_000, forecast_point=None
    )
    heavy = assess_checkpoint(
        checkpoint(0, 0, 10), weather(wind=47), load_lb=35_000, forecast_point=None
    )

    assert light.level is RiskLevel.SEVERE
    assert heavy.level is RiskLevel.NO_TRAVEL


def test_missing_forecasts_are_reported_and_excluded_from_the_average() -> None:
    items = [
        assess_checkpoint(checkpoint(0, 0, 20), weather(snow=0.7), load_lb=0, forecast_point=None),
        assess_checkpoint(checkpoint(1, 20, 25), None, load_lb=0, forecast_point=None),
    ]
    profile = summarize_risk(items)

    assert items[1].level is None
    assert profile.unknown_miles == pytest.approx(5.0)
    assert profile.average_score == pytest.approx(1.0)


def test_route_without_any_forecast_has_no_average() -> None:
    profile = summarize_risk(
        [assess_checkpoint(checkpoint(0, 0, 5), None, load_lb=0, forecast_point=None)]
    )

    assert profile.average_score is None
    assert profile.max_level is None
