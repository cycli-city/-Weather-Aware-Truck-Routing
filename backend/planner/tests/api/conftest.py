"""API test fixtures: services wired to fakes, a client, and an OpenAPI contract check."""

from __future__ import annotations

import functools
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

import pytest
from django.core.cache import cache
from django.test import Client
from drf_spectacular.generators import SchemaGenerator
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from planner.conf import get_planner_settings
from planner.container import Services
from planner.domain.geo import LatLon
from planner.domain.places import Place
from planner.domain.route import RoutingEngine
from planner.services.corridor import CorridorForecaster
from planner.services.forecasts import ForecastService
from planner.services.geocoding import GeocodingService
from planner.services.route_finder import RouteFinder
from planner.services.trip_planner import TripPlanner
from planner.tests.factories import make_route
from planner.tests.services.fakes import DictCache, FakeForecastProvider, FakeRouter, RouterCall
from planner.tests.services.test_route_finder import DIRECT, NORTH, SOUTH, scripted

ApiValidator = Callable[[str, Any], None]


class FakeGeocoder:
    PLACES: ClassVar[dict[str, Place]] = {
        "chicago": Place("Chicago", "Illinois", "US", LatLon(41.85, -87.65)),
        "denver": Place("Denver", "Colorado", "US", LatLon(39.74, -104.98)),
    }

    def search(self, query: str, *, limit: int, country_codes: Any) -> list[Place]:  # noqa: ARG002
        return [place for key, place in self.PLACES.items() if key.startswith(query.lower())][
            :limit
        ]


@pytest.fixture
def truck_router() -> FakeRouter:
    return scripted(
        RoutingEngine.VALHALLA, [make_route(DIRECT), make_route(NORTH), make_route(SOUTH)]
    )


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch, truck_router: FakeRouter) -> Iterator[Services]:
    """Replace the real service graph (and thus the network) with fakes."""
    cache.clear()
    settings = get_planner_settings()
    forecasts = ForecastService(FakeForecastProvider(), DictCache(), ttl_s=60)
    route_finder = RouteFinder(
        truck_router=truck_router,
        road_router=scripted(RoutingEngine.OSRM, []),
        cache=DictCache(),
        truck_max_distance_m=1_500_000.0,
        cache_ttl_s=60,
    )
    fake = Services(
        settings=settings,
        trip_planner=TripPlanner(
            route_finder=route_finder,
            forecast_service=forecasts,
            tare_weight_lb=35_000.0,
            speed_limit_mps=None,
            weather_location_budget=250,
        ),
        corridor_forecaster=CorridorForecaster(forecasts, radius_m=30_000.0, max_cells=80),
        geocoding=GeocodingService(FakeGeocoder(), DictCache(), ttl_s=60, country_codes=["US"]),
    )
    monkeypatch.setattr("planner.api.views.get_services", lambda: fake)
    yield fake
    cache.clear()


@pytest.fixture
def client() -> Client:
    return Client(HTTP_HOST="localhost")


@pytest.fixture
def departure() -> str:
    return (datetime.now(UTC) + timedelta(hours=1)).replace(microsecond=0).isoformat()


@functools.cache
def _openapi_registry() -> Registry[Any]:
    schema: dict[str, Any] = SchemaGenerator().get_schema(request=None, public=True)
    registry: Registry[Any] = Registry().with_resource(
        "urn:openapi", Resource.from_contents(schema, default_specification=DRAFT202012)
    )
    return registry


@pytest.fixture
def assert_matches_schema() -> ApiValidator:
    """Validate a response body against a component of the published OpenAPI schema."""

    def validate(component: str, body: Any) -> None:
        validator = Draft202012Validator(
            {"$ref": f"urn:openapi#/components/schemas/{component}"}, registry=_openapi_registry()
        )
        errors = sorted(validator.iter_errors(body), key=lambda error: list(error.path))
        assert not errors, "\n".join(
            f"{list(error.path)}: {error.message}" for error in errors[:10]
        )

    return validate


def failing_router(error: Exception) -> FakeRouter:
    def respond(_call: RouterCall) -> list[Any]:
        raise error

    return FakeRouter(RoutingEngine.VALHALLA, respond)
