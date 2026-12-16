"""OSRM adapter, exercised with a recorded response containing an alternative."""

from __future__ import annotations

import httpx
import numpy as np
import pytest

from planner.domain.geo import LatLon
from planner.domain.route import RoutingEngine, VehicleProfile
from planner.providers.errors import RouteNotFoundError
from planner.providers.osrm import OsrmRoutingProvider
from planner.providers.routing import TruckProfile
from planner.tests.conftest import load_fixture
from planner.tests.providers.conftest import make_client

AUSTIN = LatLon(30.2672, -97.7431)
HOUSTON = LatLon(29.7604, -95.3698)
TRUCK = TruckProfile(gross_weight_lb=70_000)


def make_provider(
    status: int, body: object, seen: list[httpx.Request] | None = None
) -> OsrmRoutingProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body)

    return OsrmRoutingProvider(make_client(handler), "https://osrm.test")


def test_parses_routes_with_exact_distance_and_time_profiles() -> None:
    recorded = load_fixture("osrm_route_austin_houston.json")
    routes = make_provider(200, recorded).routes(AUSTIN, HOUSTON, vehicle=TRUCK)

    assert len(routes) == 2
    for route, raw in zip(routes, recorded["routes"], strict=True):
        assert route.engine is RoutingEngine.OSRM
        assert route.profile is VehicleProfile.CAR
        # Turn penalties are folded in, so totals match the engine's exactly.
        assert route.distance_m == pytest.approx(raw["distance"])
        assert route.drive_s == pytest.approx(raw["duration"])
        assert np.all(np.diff(route.path.cum_m) >= 0.0)


def test_road_spans_prefer_route_shields() -> None:
    recorded = load_fixture("osrm_route_austin_houston.json")
    main, alternative = make_provider(200, recorded).routes(AUSTIN, HOUSTON, vehicle=TRUCK)

    # Refs such as "TX 71 Toll" and "TX 71; TX 95" both normalize to the shield.
    assert "TX-71" in {span.name for span in main.roads}
    assert "US-290" in {span.name for span in alternative.roads}
    assert main.road_at(100_000.0) == "TX-71"


def test_request_format() -> None:
    seen: list[httpx.Request] = []
    make_provider(200, load_fixture("osrm_route_austin_houston.json"), seen).routes(
        AUSTIN, HOUSTON, vehicle=TRUCK, via=LatLon(30.5, -96.5)
    )

    url = seen[0].url
    assert (
        url.path
        == "/route/v1/driving/-97.743100,30.267200;-96.500000,30.500000;-95.369800,29.760400"
    )
    assert url.params["geometries"] == "polyline6"
    assert url.params["annotations"] == "distance,duration"
    assert url.params["alternatives"] == "false"  # never with a via point


def test_no_route() -> None:
    with pytest.raises(RouteNotFoundError):
        make_provider(400, load_fixture("osrm_error_no_route.json")).routes(
            AUSTIN, HOUSTON, vehicle=TRUCK
        )
