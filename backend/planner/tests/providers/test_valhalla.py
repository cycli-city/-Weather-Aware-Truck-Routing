"""Valhalla adapter, exercised with a recorded truck-routing response."""

from __future__ import annotations

import json

import httpx
import numpy as np
import pytest

from planner.domain.geo import LatLon
from planner.domain.route import RoutingEngine, VehicleProfile
from planner.providers.errors import (
    DistanceLimitExceededError,
    LocationNotRoutableError,
    RouteNotFoundError,
)
from planner.providers.routing import TruckProfile
from planner.providers.valhalla import ValhallaRoutingProvider, build_request
from planner.tests.conftest import load_fixture
from planner.tests.providers.conftest import make_client

DALLAS = LatLon(32.7767, -96.797)
FORT_WORTH = LatLon(32.7555, -97.3308)
TRUCK = TruckProfile(gross_weight_lb=76_000)


def provider_returning(
    status: int, body: object, seen: list[httpx.Request] | None = None
) -> ValhallaRoutingProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return ValhallaRoutingProvider(make_client(handler), "https://valhalla.test/")


def test_parses_main_route_and_alternates() -> None:
    recorded = load_fixture("valhalla_route_dallas_fort_worth.json")
    routes = provider_returning(200, recorded).routes(DALLAS, FORT_WORTH, vehicle=TRUCK)

    trips = [recorded["trip"], *(alt["trip"] for alt in recorded["alternates"])]
    assert len(routes) == 3
    for route, trip in zip(routes, trips, strict=True):
        assert route.engine is RoutingEngine.VALHALLA
        assert route.profile is VehicleProfile.TRUCK
        # Distance is rescaled to the engine's reported length; maneuver times add up
        # to the summary time (Valhalla rounds each to the millisecond).
        assert route.distance_m == pytest.approx(trip["summary"]["length"] * 1000.0)
        assert route.drive_s == pytest.approx(trip["summary"]["time"], abs=0.5)
        assert np.all(np.diff(route.cum_drive_s) >= 0.0)
        assert route.path.start.lat == pytest.approx(DALLAS.lat, abs=0.01)
        assert route.path.end.lon == pytest.approx(FORT_WORTH.lon, abs=0.01)


def test_road_names_are_normalized_and_cover_the_interstate() -> None:
    recorded = load_fixture("valhalla_route_dallas_fort_worth.json")
    main = provider_returning(200, recorded).routes(DALLAS, FORT_WORTH, vehicle=TRUCK)[0]

    usage: dict[str, float] = {}
    for span in main.roads:
        usage[span.name] = usage.get(span.name, 0.0) + span.end_m - span.start_m
    assert max(usage, key=usage.__getitem__) == "I-30"
    assert main.road_at(main.distance_m / 2) == "I-30"


def test_request_uses_truck_costing_with_dimensions_and_alternates() -> None:
    payload = build_request(DALLAS, FORT_WORTH, TRUCK, via=None, alternatives=2)

    assert payload["costing"] == "truck"
    assert payload["alternates"] == 2
    assert payload["costing_options"]["truck"]["weight"] == pytest.approx(34.47, abs=0.01)
    assert payload["costing_options"]["truck"]["height"] == 4.11
    assert [location["type"] for location in payload["locations"]] == ["break", "break"]


def test_via_requests_pass_through_a_major_road_without_alternates() -> None:
    payload = build_request(DALLAS, FORT_WORTH, TRUCK, via=LatLon(33.0, -97.0), alternatives=2)

    assert "alternates" not in payload
    via = payload["locations"][1]
    assert via["type"] == "through"
    assert via["search_filter"] == {"min_road_class": "primary"}


def test_posts_json_to_the_route_endpoint() -> None:
    seen: list[httpx.Request] = []
    recorded = load_fixture("valhalla_route_dallas_fort_worth.json")
    provider_returning(200, recorded, seen).routes(DALLAS, FORT_WORTH, vehicle=TRUCK)

    assert str(seen[0].url) == "https://valhalla.test/route"
    assert json.loads(seen[0].content)["costing"] == "truck"


@pytest.mark.parametrize(
    ("fixture", "error"),
    [
        ("valhalla_error_distance_limit.json", DistanceLimitExceededError),
        ("valhalla_error_no_edges.json", LocationNotRoutableError),
    ],
)
def test_recorded_errors_map_to_domain_errors(fixture: str, error: type[Exception]) -> None:
    provider = provider_returning(400, load_fixture(fixture))
    with pytest.raises(error):
        provider.routes(DALLAS, FORT_WORTH, vehicle=TRUCK)


def test_no_path_error() -> None:
    body = {"error_code": 442, "error": "No path could be found for input", "status_code": 400}
    with pytest.raises(RouteNotFoundError):
        provider_returning(400, body).routes(DALLAS, FORT_WORTH, vehicle=TRUCK)
