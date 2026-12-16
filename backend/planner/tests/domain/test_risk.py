"""Risk classification: every boundary of the specification's table and load rules."""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from planner.domain.risk import (
    MISSING_LEVEL,
    SPEC_RULESET,
    Hazard,
    HazardRule,
    RiskLevel,
    Threshold,
    assess_risk,
    risk_levels,
)

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)


@pytest.mark.parametrize(
    ("wind_mph", "expected"),
    [
        (0.0, LOW),
        (24.99, LOW),
        (25.0, MODERATE),  # "25–34" includes 25
        (34.99, MODERATE),  # … and everything below 35
        (35.0, HIGH),
        (44.99, HIGH),
        (45.0, SEVERE),
        (54.99, SEVERE),
        (55.0, NO_TRAVEL),  # "≥55 mph"
        (90.0, NO_TRAVEL),
    ],
)
def test_wind_table(wind_mph: float, expected: RiskLevel) -> None:
    assert SPEC_RULESET.wind.classify(wind_mph) is expected


@pytest.mark.parametrize(
    ("rain_in_hr", "expected"),
    [
        (0.0, LOW),
        (0.0999, LOW),
        (0.10, MODERATE),  # "Low <0.10" → 0.10 is Moderate
        (0.25, MODERATE),  # shared endpoint belongs to the lower band
        (0.2501, HIGH),
        (0.50, HIGH),
        (0.5001, SEVERE),
        (1.00, SEVERE),  # "No Travel >1.00" → 1.00 is Severe
        (1.0001, NO_TRAVEL),
    ],
)
def test_rain_table(rain_in_hr: float, expected: RiskLevel) -> None:
    assert SPEC_RULESET.rain.classify(rain_in_hr) is expected


@pytest.mark.parametrize(
    ("snow_in_hr", "expected"),
    [
        (0.0, LOW),
        (0.499, LOW),
        (0.5, MODERATE),
        (1.0, MODERATE),
        (1.001, HIGH),
        (2.0, HIGH),
        (2.001, SEVERE),
        (3.0, SEVERE),
        (3.001, NO_TRAVEL),
    ],
)
def test_snow_table(snow_in_hr: float, expected: RiskLevel) -> None:
    assert SPEC_RULESET.snow.classify(snow_in_hr) is expected


@pytest.mark.parametrize(
    ("wind_mph", "load_lb", "expected"),
    [
        # ≥55 mph → No Travel for any load
        (55.0, 0.0, NO_TRAVEL),
        (70.0, 80_000.0, NO_TRAVEL),
        # 45–54 mph + >30,000 lb → No Travel (strictly greater than 30,000)
        (45.0, 30_000.0, SEVERE),
        (45.0, 30_000.01, NO_TRAVEL),
        (54.99, 45_000.0, NO_TRAVEL),
        (50.0, 10_000.0, SEVERE),
        # 35–44 mph + >40,000 lb → Severe
        (35.0, 40_000.0, HIGH),
        (35.0, 40_000.01, SEVERE),
        (44.99, 45_000.0, SEVERE),
        (40.0, 35_000.0, HIGH),  # the 30,000 lb rule only covers 45–54 mph
        # Outside every load band the table applies unchanged
        (34.99, 80_000.0, MODERATE),
        (10.0, 80_000.0, LOW),
    ],
)
def test_load_rules(wind_mph: float, load_lb: float, expected: RiskLevel) -> None:
    result = assess_risk(wind_mph=wind_mph, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=load_lb)
    assert result.wind.level is expected
    assert result.level is expected


def test_load_escalation_is_reported() -> None:
    result = assess_risk(wind_mph=47.0, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=36_000.0)

    assert result.wind.table_level is SEVERE
    assert result.wind.level is NO_TRAVEL
    assert result.wind.escalated_by_load
    assert result.wind.load_rule is not None
    assert result.wind.load_rule.min_load_lb == 30_000.0


def test_table_no_travel_needs_no_load_rule() -> None:
    result = assess_risk(wind_mph=60.0, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=0.0)

    assert result.level is NO_TRAVEL
    assert result.wind.load_rule is None
    assert not result.wind.escalated_by_load


def test_overall_level_is_the_worst_hazard() -> None:
    result = assess_risk(wind_mph=20.0, rain_in_hr=0.3, snow_in_hr=0.6, load_lb=20_000.0)

    assert (result.wind.level, result.rain.level, result.snow.level) == (LOW, HIGH, MODERATE)
    assert result.level is HIGH
    assert [driver.hazard for driver in result.drivers] == [Hazard.RAIN]


def test_ties_report_every_driving_hazard() -> None:
    result = assess_risk(wind_mph=36.0, rain_in_hr=0.3, snow_in_hr=0.0, load_lb=0.0)

    assert {driver.hazard for driver in result.drivers} == {Hazard.WIND, Hazard.RAIN}


def test_low_risk_has_no_drivers() -> None:
    result = assess_risk(wind_mph=5.0, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=10_000.0)

    assert result.level is LOW
    assert result.drivers == ()


@pytest.mark.parametrize("load_lb", [-1.0, math.nan])
def test_invalid_load_is_rejected(load_lb: float) -> None:
    with pytest.raises(ValueError, match="load_lb"):
        assess_risk(wind_mph=5.0, rain_in_hr=0.0, snow_in_hr=0.0, load_lb=load_lb)


def test_missing_measurement_is_rejected() -> None:
    with pytest.raises(ValueError, match="missing"):
        SPEC_RULESET.rain.classify(math.nan)


def test_rule_thresholds_must_ascend() -> None:
    with pytest.raises(ValueError, match="ascending"):
        HazardRule(
            Hazard.WIND,
            "mph",
            (Threshold(HIGH, 35.0, inclusive=True), Threshold(MODERATE, 25.0, inclusive=True)),
        )


measurements = st.floats(min_value=0.0, max_value=200.0, allow_nan=False)
loads = st.floats(min_value=0.0, max_value=80_000.0, allow_nan=False)


@given(measurements, measurements, measurements, loads, measurements)
def test_risk_never_decreases_when_any_input_grows(
    wind: float, rain: float, snow: float, load: float, extra: float
) -> None:
    base = assess_risk(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=load).level
    for grown in (
        assess_risk(wind_mph=wind + extra, rain_in_hr=rain, snow_in_hr=snow, load_lb=load),
        assess_risk(wind_mph=wind, rain_in_hr=rain + extra, snow_in_hr=snow, load_lb=load),
        assess_risk(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow + extra, load_lb=load),
        assess_risk(
            wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=min(load + extra * 400, 80_000)
        ),
    ):
        assert grown.level >= base


@given(measurements, measurements, measurements, loads)
def test_overall_level_is_max_of_hazards(
    wind: float, rain: float, snow: float, load: float
) -> None:
    result = assess_risk(wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow, load_lb=load)
    assert result.level == max(hazard.level for hazard in result.hazards)


@given(
    st.lists(st.tuples(measurements, measurements, measurements), min_size=1, max_size=40),
    loads,
)
def test_vectorized_levels_agree_with_assess_risk(
    samples: list[tuple[float, float, float]], load: float
) -> None:
    wind, rain, snow = (np.array(column) for column in zip(*samples, strict=True))
    vectorized = risk_levels(wind, rain, snow, load_lb=load)
    expected = [
        assess_risk(wind_mph=w, rain_in_hr=r, snow_in_hr=s, load_lb=load).level
        for w, r, s in samples
    ]
    assert vectorized.tolist() == [int(level) for level in expected]


@pytest.mark.parametrize(
    ("wind", "rain", "snow", "load", "expected"),
    [
        (34.99, 0.25, 1.0, 45_000.0, MODERATE),  # every boundary on the "lower" side
        (35.0, 0.0, 0.0, 40_000.01, SEVERE),
        (45.0, 0.0, 0.0, 30_000.01, NO_TRAVEL),
        (0.0, 1.0001, 0.0, 0.0, NO_TRAVEL),
    ],
)
def test_vectorized_boundaries(
    wind: float, rain: float, snow: float, load: float, expected: RiskLevel
) -> None:
    assert risk_levels([wind], [rain], [snow], load_lb=load)[0] == expected


def test_vectorized_missing_values() -> None:
    levels = risk_levels([10.0, math.nan], [0.0, 0.0], [0.0, 0.0], load_lb=0.0)
    assert levels.tolist() == [int(LOW), MISSING_LEVEL]
