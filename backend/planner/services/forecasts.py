"""Hourly forecasts for many locations: lattice snapping, caching and batching.

Weather APIs bill per location (Open-Meteo's free tier: 600 locations/minute),
so locations are budgeted:

* Points are snapped to a lattice. The finest lattice whose distinct points fit
  the budget is used (0.01° ≈ 1 km, which is finer than the 3 km forecast models
  behind the API, up to 0.5° for very long trips at 10-mile sampling). The
  chosen lattice is reported with the plan, so the trade-off is transparent.
* Forecasts are cached per (location, UTC day), so overlapping routes, repeated
  plans and the heatmap reuse each other's data.
* Cache misses are fetched in batches of up to 100 locations, concurrently.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Final, Protocol

from planner.domain.geo import LatLon
from planner.domain.weather import HourlyForecast
from planner.services.cache import Cache
from planner.services.concurrency import map_concurrently

logger = logging.getLogger(__name__)

LATTICE_LADDER_DEG: Final = (0.01, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.5)
_MAX_CONCURRENT_BATCHES: Final = 2  # gentle bursts: free tiers throttle spikes


class ForecastProvider(Protocol):
    @property
    def max_locations_per_request(self) -> int: ...

    def hourly_forecasts(
        self, points: Sequence[LatLon], *, first_day: date, last_day: date
    ) -> list[HourlyForecast]: ...


@dataclass(frozen=True, slots=True)
class ForecastResult:
    series: Mapping[LatLon, HourlyForecast]
    fetched_locations: int  # cache misses: what this request cost upstream
    cached_locations: int


def snap_to_lattice(point: LatLon, step_deg: float) -> LatLon:
    return LatLon(
        round(round(point.lat / step_deg) * step_deg, 6),
        round(round(point.lon / step_deg) * step_deg, 6),
    )


def choose_lattice(points: Iterable[LatLon], budget: int) -> float:
    """The finest lattice on which the distinct snapped points fit ``budget``."""
    unique = set(points)
    for step in LATTICE_LADDER_DEG:
        if len({snap_to_lattice(point, step) for point in unique}) <= budget:
            return step
    return LATTICE_LADDER_DEG[-1]


class ForecastService:
    def __init__(self, provider: ForecastProvider, cache: Cache, *, ttl_s: int) -> None:
        self._provider = provider
        self._cache = cache
        self._ttl_s = ttl_s

    def hourly(self, points: Iterable[LatLon], *, start: datetime, end: datetime) -> ForecastResult:
        """Series covering at least ``[start, end]`` (whole UTC days) for every point."""
        unique = list(dict.fromkeys(points))
        days = _utc_days(start, end)
        keys = {(point, day): _cache_key(point, day) for point in unique for day in days}
        cached = self._cache.get_many(list(keys.values()))

        missing = [point for point in unique if any(keys[point, day] not in cached for day in days)]
        fetched = self._fetch(missing, days[0], days[-1]) if missing else {}
        if fetched:
            self._cache.set_many(
                {
                    _cache_key(point, day_start.date()): part
                    for point, forecast in fetched.items()
                    for day_start, part in forecast.split_by_day()
                },
                self._ttl_s,
            )

        series = {
            point: fetched[point]
            if point in fetched
            else HourlyForecast.concatenate([cached[keys[point, day]] for day in days])
            for point in unique
        }
        logger.info(
            "forecasts: %d locations (%d fetched, %d cached) over %d day(s)",
            len(unique),
            len(missing),
            len(unique) - len(missing),
            len(days),
        )
        return ForecastResult(
            series=series,
            fetched_locations=len(missing),
            cached_locations=len(unique) - len(missing),
        )

    def _fetch(
        self, points: Sequence[LatLon], first_day: date, last_day: date
    ) -> dict[LatLon, HourlyForecast]:
        size = self._provider.max_locations_per_request
        batches = [points[start : start + size] for start in range(0, len(points), size)]
        results = map_concurrently(
            lambda batch: self._provider.hourly_forecasts(
                batch, first_day=first_day, last_day=last_day
            ),
            batches,
            max_workers=_MAX_CONCURRENT_BATCHES,
        )
        return {
            point: forecast
            for batch, forecasts in zip(batches, results, strict=True)
            for point, forecast in zip(batch, forecasts, strict=True)
        }


def floor_to_hour(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def _utc_days(start: datetime, end: datetime) -> list[date]:
    first, last = start.astimezone(UTC).date(), end.astimezone(UTC).date()
    if last < first:
        raise ValueError("end must not precede start.")
    return [first + timedelta(days=offset) for offset in range((last - first).days + 1)]


def _cache_key(point: LatLon, day: date) -> str:
    return f"wx:v1:{point.lat:.4f},{point.lon:.4f}:{day.isoformat()}"
