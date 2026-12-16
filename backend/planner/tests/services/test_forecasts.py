"""ForecastService: lattice budget, per-day caching and batching."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from planner.domain.geo import LatLon
from planner.services.forecasts import (
    LATTICE_LADDER_DEG,
    ForecastService,
    choose_lattice,
    floor_to_hour,
    snap_to_lattice,
)
from planner.tests.services.fakes import DictCache, FakeForecastProvider

START = datetime(2026, 12, 16, 15, 20, tzinfo=UTC)


def grid_points(count: int, *, step: float = 0.003) -> list[LatLon]:
    return [LatLon(40.0 + index * step, -100.0) for index in range(count)]


def test_snap_to_lattice() -> None:
    assert snap_to_lattice(LatLon(40.0049, -99.996), 0.01) == LatLon(40.0, -100.0)
    assert snap_to_lattice(LatLon(40.074, -100.12), 0.05) == LatLon(40.05, -100.1)


def test_finest_lattice_within_budget_is_chosen() -> None:
    points = grid_points(300)  # 0.003° apart, ~0.9° span
    assert choose_lattice(points, budget=1000) == 0.01
    assert choose_lattice(points, budget=50) == 0.02
    assert choose_lattice(points, budget=1) == LATTICE_LADDER_DEG[-1]


def test_floor_to_hour() -> None:
    assert floor_to_hour(START) == datetime(2026, 12, 16, 15, tzinfo=UTC)


def test_fetches_once_then_serves_from_cache() -> None:
    provider = FakeForecastProvider()
    service = ForecastService(provider, DictCache(), ttl_s=600)
    points = grid_points(3)

    first = service.hourly(points, start=START, end=START + timedelta(hours=30))
    second = service.hourly(points, start=START, end=START + timedelta(hours=30))

    assert (first.fetched_locations, first.cached_locations) == (3, 0)
    assert (second.fetched_locations, second.cached_locations) == (0, 3)
    assert provider.batches == [3]
    assert second.series[points[0]].covers(START + timedelta(hours=30))


def test_series_cover_whole_utc_days_of_the_window() -> None:
    service = ForecastService(FakeForecastProvider(), DictCache(), ttl_s=600)
    result = service.hourly(grid_points(1), start=START, end=START + timedelta(hours=40))
    series = next(iter(result.series.values()))

    assert series.start == datetime(2026, 12, 16, tzinfo=UTC)
    assert series.hours == 72  # Dec 16, 17 and 18


def test_partial_cache_hits_only_fetch_missing_locations() -> None:
    provider = FakeForecastProvider()
    service = ForecastService(provider, DictCache(), ttl_s=600)
    service.hourly(grid_points(2), start=START, end=START)
    result = service.hourly(grid_points(5), start=START, end=START)

    assert provider.batches == [2, 3]
    assert result.fetched_locations == 3


def test_large_requests_are_batched() -> None:
    provider = FakeForecastProvider(max_locations_per_request=100)
    service = ForecastService(provider, DictCache(), ttl_s=600)
    result = service.hourly(grid_points(250), start=START, end=START)

    assert sorted(provider.batches) == [50, 100, 100]
    assert len(result.series) == 250


def test_duplicate_points_are_requested_once() -> None:
    provider = FakeForecastProvider()
    service = ForecastService(provider, DictCache(), ttl_s=600)
    point = LatLon(40.0, -100.0)
    result = service.hourly([point, point, point], start=START, end=START)

    assert provider.batches == [1]
    assert list(result.series) == [point]


def test_window_must_not_be_reversed() -> None:
    service = ForecastService(FakeForecastProvider(), DictCache(), ttl_s=600)
    with pytest.raises(ValueError, match="precede"):
        service.hourly(grid_points(1), start=START, end=START - timedelta(days=1))
