"""In-memory fakes for service tests: deterministic, inspectable, no network."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

import numpy as np

from planner.domain.geo import LatLon
from planner.domain.route import DrivingRoute, RoutingEngine
from planner.domain.weather import HourlyForecast
from planner.providers.routing import TruckProfile


class DictCache:
    """A cache backed by a dict (TTL ignored) that counts lookups."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any, timeout: float | None = None) -> None:  # noqa: ARG002
        self.data[key] = value

    def get_many(self, keys: Iterable[str]) -> dict[str, Any]:
        return {key: self.data[key] for key in keys if key in self.data}

    def set_many(self, data: dict[str, Any], timeout: float | None = None) -> list[Any]:  # noqa: ARG002
        self.data.update(data)
        return []


@dataclass
class RouterCall:
    origin: LatLon
    destination: LatLon
    via: LatLon | None


@dataclass
class FakeRouter:
    """Returns scripted routes; ``respond`` decides per call (may raise)."""

    engine_value: RoutingEngine
    respond: Callable[[RouterCall], list[DrivingRoute]]
    calls: list[RouterCall] = field(default_factory=list)

    @property
    def engine(self) -> RoutingEngine:
        return self.engine_value

    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        vehicle: TruckProfile,  # noqa: ARG002
        via: LatLon | None = None,
        alternatives: int = 2,  # noqa: ARG002
    ) -> list[DrivingRoute]:
        call = RouterCall(origin, destination, via)
        self.calls.append(call)
        return self.respond(call)


WeatherFunction = Callable[[LatLon, np.ndarray], dict[str, np.ndarray]]


def calm_weather(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
    zeros = np.zeros(hours.size)
    return {"wind": zeros + 5.0, "rain": zeros, "snow": zeros}


@dataclass
class FakeForecastProvider:
    """Synthesizes hourly series from ``weather(point, hour_index_array)``."""

    weather: WeatherFunction = calm_weather
    max_locations_per_request: int = 100
    batches: list[int] = field(default_factory=list)
    fail_with: Exception | None = None

    def hourly_forecasts(
        self, points: Sequence[LatLon], *, first_day: date, last_day: date
    ) -> list[HourlyForecast]:
        if self.fail_with is not None:
            raise self.fail_with
        self.batches.append(len(points))
        start = datetime.combine(first_day, datetime.min.time(), tzinfo=UTC)
        hours = np.arange(((last_day - first_day).days + 1) * 24)
        series = []
        for point in points:
            values = self.weather(point, hours)
            series.append(
                HourlyForecast(
                    start=start,
                    wind_mph=values["wind"],
                    gust_mph=values["wind"] * 1.4,
                    rain_in=values["rain"],
                    snow_in=values["snow"],
                    temperature_f=np.full(hours.size, 30.0),
                    weather_code=np.full(hours.size, 3.0),
                )
            )
        return series
