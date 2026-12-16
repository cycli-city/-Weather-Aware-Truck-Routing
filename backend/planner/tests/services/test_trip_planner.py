"""TripPlanner end to end, with fake routers and synthetic weather."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from planner.domain.geo import LatLon
from planner.domain.recommendation import Criterion
from planner.domain.risk import RiskLevel
from planner.domain.route import DrivingRoute, RoutingEngine
from planner.providers.errors import UpstreamRateLimitedError
from planner.services.forecasts import ForecastService
from planner.services.notices import NoticeCode, retry_hint
from planner.services.route_finder import RouteFinder
from planner.services.trip_planner import InvalidTripError, TripPlanner, TripRequest, Waypoint
from planner.tests.factories import make_route
from planner.tests.services.fakes import (
    DictCache,
    FakeForecastProvider,
    WeatherFunction,
    calm_weather,
)
from planner.tests.services.test_route_finder import DIRECT, NORTH, SOUTH, scripted

DEPARTURE = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
NOW = DEPARTURE - timedelta(minutes=5)


def storm_over_direct_route(wind_mph: float) -> WeatherFunction:
    """High wind around the direct route's midpoint (lat 40.0, lon -89); calm elsewhere."""

    def weather(point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        in_storm = abs(point.lat - 40.0) < 0.1 and abs(point.lon + 89.0) < 0.4
        wind = np.full(hours.size, wind_mph if in_storm else 5.0)
        return {"wind": wind, "rain": np.zeros(hours.size), "snow": np.zeros(hours.size)}

    return weather


def make_planner(
    weather: WeatherFunction = calm_weather,
    *,
    routes: list[DrivingRoute] | None = None,
    provider: FakeForecastProvider | None = None,
) -> TripPlanner:
    truck = scripted(
        RoutingEngine.VALHALLA,
        routes
        if routes is not None
        else [make_route(DIRECT), make_route(NORTH), make_route(SOUTH)],
    )
    route_finder = RouteFinder(
        truck_router=truck,
        road_router=scripted(RoutingEngine.OSRM, []),  # nothing extra to offer
        cache=DictCache(),
        truck_max_distance_m=1_500_000.0,
        cache_ttl_s=60,
    )
    forecasts = ForecastService(provider or FakeForecastProvider(weather), DictCache(), ttl_s=60)
    return TripPlanner(
        route_finder=route_finder,
        forecast_service=forecasts,
        tare_weight_lb=35_000.0,
        speed_limit_mps=None,
        weather_location_budget=250,
        clock=lambda: NOW,
    )


def request(load_lb: float = 20_000.0, *, interval_mi: int = 10, hos: bool = True) -> TripRequest:
    return TripRequest(
        origin=Waypoint(LatLon(40.0, -90.0), "Origin"),
        destination=Waypoint(LatLon(40.0, -88.0), "Destination"),
        departure=DEPARTURE,
        load_lb=load_lb,
        checkpoint_interval_mi=interval_mi,
        hos_breaks=hos,
    )


def test_recommends_the_route_that_avoids_the_storm() -> None:
    plan = make_planner(storm_over_direct_route(50.0)).plan(request(load_lb=20_000))

    direct = plan.route("A")  # fastest, so labelled A
    assert direct.risk is not None
    assert direct.risk.miles(RiskLevel.SEVERE) > 0
    assert plan.recommendation.route_id != "A"
    assert plan.recommendation.decisive is Criterion.SEVERE_MILES


def test_heavier_load_escalates_the_same_wind_to_no_travel() -> None:
    light = make_planner(storm_over_direct_route(50.0)).plan(request(load_lb=30_000))
    heavy = make_planner(storm_over_direct_route(50.0)).plan(request(load_lb=30_001))

    light_risk, heavy_risk = light.route("A").risk, heavy.route("A").risk
    assert light_risk is not None
    assert heavy_risk is not None
    assert light_risk.miles(RiskLevel.NO_TRAVEL) == 0
    assert heavy_risk.miles(RiskLevel.NO_TRAVEL) > 0
    assert heavy.recommendation.decisive is Criterion.NO_TRAVEL_MILES


def test_calm_weather_recommends_the_fastest_route() -> None:
    plan = make_planner().plan(request())

    assert plan.recommendation.route_id == "A"
    assert plan.recommendation.decisive is Criterion.TRAVEL_TIME
    assert plan.notices == ()


def test_weather_is_sampled_at_each_checkpoint_eta() -> None:
    def rising_wind(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        zeros = np.zeros(hours.size)
        return {"wind": hours.astype(float), "rain": zeros, "snow": zeros}  # 1 mph per hour

    plan = make_planner(rising_wind).plan(request())
    for item in plan.route("A").checkpoints:
        assert item.conditions is not None
        eta = item.checkpoint.eta
        hours_since_midnight = (eta - eta.replace(hour=0, minute=0, second=0)) / timedelta(hours=1)
        assert item.conditions.wind_mph == pytest.approx(hours_since_midnight, abs=1e-6)


def test_weather_outage_degrades_to_time_ranking_with_a_notice() -> None:
    provider = FakeForecastProvider(
        fail_with=UpstreamRateLimitedError("limit", provider="open-meteo", retry_after_s=42.0)
    )
    plan = make_planner(provider=provider).plan(request())

    assert all(route.risk is None for route in plan.routes)
    assert not plan.recommendation.weather_aware
    assert plan.weather is None
    notice = next(n for n in plan.notices if n.code is NoticeCode.WEATHER_UNAVAILABLE)
    assert notice.message.endswith("Try again in a minute.")


def test_every_route_in_no_travel_conditions_raises_a_warning() -> None:
    def gale(_point: LatLon, hours: np.ndarray) -> dict[str, np.ndarray]:
        zeros = np.zeros(hours.size)
        return {"wind": zeros + 60.0, "rain": zeros, "snow": zeros}

    plan = make_planner(gale).plan(request())
    assert NoticeCode.NO_SAFE_ROUTE in {notice.code for notice in plan.notices}


def test_hours_of_service_breaks_extend_long_trips() -> None:
    long_route = make_route([(40.0, -100.0), (40.0, -85.0)])  # ~790 mi ≈ 13 h at 60 mph
    with_hos = make_planner(routes=[long_route]).plan(request(hos=True)).route("A")
    without = make_planner(routes=[long_route]).plan(request(hos=False)).route("A")

    assert without.travel_s == pytest.approx(long_route.drive_s, abs=1)
    assert with_hos.travel_s == pytest.approx(long_route.drive_s + 10.5 * 3600, abs=1)
    assert [stop.kind.value for stop in with_hos.stops] == ["break", "rest"]


def test_routes_are_labelled_and_ordered() -> None:
    plan = make_planner().plan(request(interval_mi=25))

    assert [route.route_id for route in plan.routes] == ["A", "B", "C"]
    assert all(route.label.startswith("via") for route in plan.routes)
    assert plan.weather is not None
    assert plan.weather.lattice_deg == 0.01
    assert plan.generated_at == NOW


def test_identical_endpoints_are_rejected() -> None:
    trip = request()
    same = TripRequest(trip.origin, trip.origin, trip.departure, 0.0, 10, hos_breaks=True)
    with pytest.raises(InvalidTripError):
        make_planner().plan(same)


@pytest.mark.parametrize(
    ("retry_after_s", "hint"),
    [
        (None, "Try again in a minute."),
        (30.0, "Try again in a minute."),
        (600.0, "Try again in about 10 minutes."),
        (86_400.0, "The provider's quota is exhausted for now; try again later."),
    ],
)
def test_retry_hints_are_human(retry_after_s: float | None, hint: str) -> None:
    assert retry_hint(retry_after_s) == hint
