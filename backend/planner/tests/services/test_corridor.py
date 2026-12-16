"""CorridorForecaster: frame layout, byte encoding and load-aware risk."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np

from planner.domain.geo import LatLon, Path
from planner.services.corridor import CHANNELS, MISSING_BYTE, CorridorForecaster
from planner.services.forecasts import ForecastService
from planner.tests.services.fakes import DictCache, FakeForecastProvider, WeatherFunction

START = datetime(2026, 12, 16, 15, 40, tzinfo=UTC)
PATH = Path.from_points([(40.0, -90.0), (40.0, -88.0)])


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

    assert np.all(frame[:, 1] == round(33.3 / CHANNELS[1].scale))  # wind 0.5 mph steps
    assert np.all(frame[:, 2] == round(0.37 / CHANNELS[2].scale))
    assert np.all(frame[:, 3] == round(1.5 / CHANNELS[3].scale))
    assert np.all(frame[:, 0] == 2)  # rain 0.37 in/hr → High


def test_risk_channel_applies_load_rules() -> None:
    light = forecaster(constant(47.0)).forecast([PATH], start=START, load_lb=20_000.0)
    heavy = forecaster(constant(47.0)).forecast([PATH], start=START, load_lb=35_000.0)

    assert np.all(light.frames[..., 0] == 3)  # Severe
    assert np.all(heavy.frames[..., 0] == 4)  # No Travel


def test_out_of_range_values_saturate_below_the_missing_marker() -> None:
    result = forecaster(constant(wind=300.0)).forecast([PATH], start=START, load_lb=0.0)
    assert np.all(result.frames[..., 1] == MISSING_BYTE - 1)


def test_missing_forecasts_are_marked_in_every_channel() -> None:
    def gappy(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        wind = np.full(hours.size, 5.0)
        wind[15 + 3] = np.nan  # 18:00 UTC on the first day → frame 3
        return {"wind": wind, "rain": np.zeros(hours.size), "snow": np.zeros(hours.size)}

    result = forecaster(gappy).forecast([PATH], start=START, load_lb=0.0)
    assert np.all(result.frames[3, :, 0] == MISSING_BYTE)
    assert np.all(result.frames[3, :, 1] == MISSING_BYTE)
    assert np.all(result.frames[4, :, 0] == 0)
