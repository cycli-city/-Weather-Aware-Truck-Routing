"""CorridorForecaster: frame layout, byte encoding and the per-channel risk lookups."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from planner.domain.geo import LatLon, Path
from planner.domain.risk import SPEC_RULESET, Hazard, RiskLevel, risk_levels
from planner.services.corridor import CHANNELS, MISSING_BYTE, CorridorForecaster
from planner.services.forecasts import ForecastService
from planner.tests.services.fakes import DictCache, FakeForecastProvider, WeatherFunction

START = datetime(2026, 12, 16, 15, 40, tzinfo=UTC)
PATH = Path.from_points([(40.0, -90.0), (40.0, -88.0)])
WIND, RAIN, SNOW = range(3)


def forecaster(weather: WeatherFunction) -> CorridorForecaster:
    service = ForecastService(FakeForecastProvider(weather), DictCache(), ttl_s=60)
    return CorridorForecaster(service, radius_m=30_000.0, max_cells=120)


def constant(wind: float, rain: float = 0.0, snow: float = 0.0) -> WeatherFunction:
    def weather(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        return {
            "wind": np.full(hours.size, wind),
            "rain": np.full(hours.size, rain),
            "snow": np.full(hours.size, snow),
        }

    return weather


def test_channels_are_wind_rain_and_snow() -> None:
    assert [channel.hazard for channel in CHANNELS] == [Hazard.WIND, Hazard.RAIN, Hazard.SNOW]


def test_frames_cover_48_hours_from_the_departure_hour() -> None:
    result = forecaster(constant(5.0)).forecast([PATH], start=START, load_lb=0.0)

    assert result.start == datetime(2026, 12, 16, 15, tzinfo=UTC)
    assert result.frames.shape == (49, result.grid.active.size, len(CHANNELS))
    assert 0 < result.grid.active.size <= 120


def test_values_are_quantized_with_documented_scales() -> None:
    result = forecaster(constant(wind=33.3, rain=0.37, snow=1.5)).forecast(
        [PATH], start=START, load_lb=0.0
    )
    frame = result.frames[10]

    assert np.all(frame[:, WIND] == round(33.3 / CHANNELS[WIND].scale))  # 0.5 mph steps
    assert np.all(frame[:, RAIN] == round(0.37 / CHANNELS[RAIN].scale))
    assert np.all(frame[:, SNOW] == round(1.5 / CHANNELS[SNOW].scale))


def test_risk_lookups_apply_the_load_rules_to_wind() -> None:
    def wind_lookup(load_lb: float) -> tuple[int, ...]:
        result = forecaster(constant(5.0)).forecast([PATH], start=START, load_lb=load_lb)
        return result.channels[WIND].risk_levels

    byte_47_mph = round(47.0 / CHANNELS[WIND].scale)
    assert wind_lookup(20_000.0)[byte_47_mph] == RiskLevel.SEVERE
    assert wind_lookup(35_000.0)[byte_47_mph] == RiskLevel.NO_TRAVEL


def test_risk_lookups_cover_every_byte_value_but_the_missing_marker() -> None:
    result = forecaster(constant(5.0)).forecast([PATH], start=START, load_lb=0.0)

    for encoded in result.channels:
        assert len(encoded.risk_levels) == MISSING_BYTE
        assert encoded.risk_levels[0] == RiskLevel.LOW
        assert list(encoded.risk_levels) == sorted(encoded.risk_levels)  # monotone


@given(
    st.integers(0, MISSING_BYTE - 1),
    st.integers(0, MISSING_BYTE - 1),
    st.integers(0, MISSING_BYTE - 1),
    st.sampled_from([0.0, 25_000.0, 30_000.0, 30_001.0, 40_000.0, 40_001.0, 80_000.0]),
)
def test_max_of_channel_lookups_equals_the_full_ruleset(
    wind: int, rain: int, snow: int, load_lb: float
) -> None:
    """The browser classifies a pixel as max(lookup[byte]) over channels; that must
    be exactly the server's rule evaluation for the same (quantized) weather."""
    lookups = [channel.risk_lookup(load_lb=load_lb, ruleset=SPEC_RULESET) for channel in CHANNELS]
    bytes_ = (wind, rain, snow)
    from_lookups = max(lookup[value] for lookup, value in zip(lookups, bytes_, strict=True))

    values = [value * channel.scale for value, channel in zip(bytes_, CHANNELS, strict=True)]
    expected = risk_levels([values[0]], [values[1]], [values[2]], load_lb=load_lb)[0]
    assert from_lookups == expected


def test_out_of_range_values_saturate_below_the_missing_marker() -> None:
    result = forecaster(constant(wind=300.0)).forecast([PATH], start=START, load_lb=0.0)
    assert np.all(result.frames[..., WIND] == MISSING_BYTE - 1)


def test_missing_forecasts_are_marked() -> None:
    def gappy(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        wind = np.full(hours.size, 5.0)
        wind[15 + 3] = np.nan  # 18:00 UTC on the first day → frame 3
        return {"wind": wind, "rain": np.zeros(hours.size), "snow": np.zeros(hours.size)}

    result = forecaster(gappy).forecast([PATH], start=START, load_lb=0.0)
    assert np.all(result.frames[3, :, WIND] == MISSING_BYTE)
    assert np.all(result.frames[4, :, WIND] == round(5.0 / CHANNELS[WIND].scale))
