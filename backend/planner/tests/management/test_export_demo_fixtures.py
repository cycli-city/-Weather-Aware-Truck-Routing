"""The synthetic storm behind the frontend's E2E fixtures (deterministic, not a forecast)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import numpy as np

from planner.domain.geo import LatLon
from planner.domain.risk import RiskLevel, risk_levels
from planner.management.commands.export_demo_fixtures import SyntheticStormProvider

DEPARTURE = datetime(2026, 12, 17, 15, tzinfo=UTC)
CENTRE = LatLon(41.6, -109.6)
FAR_AWAY = LatLon(35.0, -100.0)


def winds(*points: LatLon) -> list[np.ndarray]:
    """Hourly sustained wind from 00:00 UTC on the departure day, per point."""
    storm = SyntheticStormProvider(DEPARTURE)
    series = storm.hourly_forecasts(
        points, first_day=date(2026, 12, 17), last_day=date(2026, 12, 18)
    )
    result = []
    for forecast in series:
        values = forecast.hourly_values(datetime(2026, 12, 17, tzinfo=UTC), 48)
        assert values is not None
        result.append(np.asarray(values.wind_mph))
    return result


def test_storm_core_is_no_travel_and_far_away_is_calm_at_departure() -> None:
    centre, far = winds(CENTRE, FAR_AWAY)
    hour = DEPARTURE.hour

    assert risk_levels([centre[hour]], [0.0], [0.0], load_lb=0.0)[0] == RiskLevel.NO_TRAVEL
    assert far[hour] < 25.0


def test_storm_drifts_east() -> None:
    centre, downwind = winds(CENTRE, LatLon(41.6, -107.4))  # ~6 h east at 0.37° per hour
    hour = DEPARTURE.hour

    assert centre[hour] > centre[hour + 6]
    assert downwind[hour + 6] > downwind[hour]


def test_output_is_reproducible() -> None:
    np.testing.assert_array_equal(winds(CENTRE)[0], winds(CENTRE)[0])
