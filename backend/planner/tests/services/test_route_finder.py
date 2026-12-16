"""RouteFinder: three distinct options via alternates, detours and engine fallback."""

from __future__ import annotations

import pytest

from planner.domain.geo import LatLon, haversine_m
from planner.domain.route import DrivingRoute, RoutingEngine
from planner.providers.errors import RouteNotFoundError, UpstreamUnavailableError
from planner.providers.routing import TruckProfile
from planner.services.notices import NoticeCode
from planner.services.route_finder import RouteFinder
from planner.tests.factories import make_route
from planner.tests.services.fakes import DictCache, FakeRouter, RouterCall

ORIGIN, DESTINATION = LatLon(40.0, -90.0), LatLon(40.0, -88.0)
TRUCK = TruckProfile(gross_weight_lb=77_000)
DIRECT = [(40.0, -90.0), (40.0, -88.0)]
NORTH = [(40.0, -90.0), (40.4, -89.0), (40.0, -88.0)]
SOUTH = [(40.0, -90.0), (39.6, -89.0), (40.0, -88.0)]


def finder(truck: FakeRouter, road: FakeRouter, *, limit_m: float = 1_500_000.0) -> RouteFinder:
    return RouteFinder(
        truck_router=truck,
        road_router=road,
        cache=DictCache(),
        truck_max_distance_m=limit_m,
        cache_ttl_s=600,
    )


def scripted(
    engine: RoutingEngine, direct: list[DrivingRoute], detour: DrivingRoute | None = None
) -> FakeRouter:
    def respond(call: RouterCall) -> list[DrivingRoute]:
        if call.via is None:
            return direct
        if detour is None:
            raise RouteNotFoundError("no detour", provider=engine.value)
        return [detour]

    return FakeRouter(engine, respond)


def unused(engine: RoutingEngine) -> FakeRouter:
    def respond(_call: RouterCall) -> list[DrivingRoute]:
        raise AssertionError("this router should not be called")

    return FakeRouter(engine, respond)


def test_native_alternates_suffice_and_are_sorted_fastest_first() -> None:
    slow_north = make_route(NORTH, speed_mph=55)
    truck = scripted(RoutingEngine.VALHALLA, [slow_north, make_route(DIRECT), make_route(SOUTH)])
    search = finder(truck, unused(RoutingEngine.OSRM)).find(ORIGIN, DESTINATION, TRUCK)

    assert len(search.routes) == 3
    assert [route.drive_s for route in search.routes] == sorted(r.drive_s for r in search.routes)
    assert search.notices == ()
    assert len(truck.calls) == 1


def test_detours_complete_the_set_using_the_same_engine() -> None:
    truck = scripted(
        RoutingEngine.VALHALLA, [make_route(DIRECT), make_route(NORTH)], detour=make_route(SOUTH)
    )
    search = finder(truck, unused(RoutingEngine.OSRM)).find(ORIGIN, DESTINATION, TRUCK)

    assert len(search.routes) == 3
    assert all(route.engine is RoutingEngine.VALHALLA for route in search.routes)
    assert any(call.via is not None for call in truck.calls)


def test_truck_router_failure_falls_back_to_road_router() -> None:
    def broken(_call: RouterCall) -> list[DrivingRoute]:
        raise UpstreamUnavailableError("down", provider="valhalla")

    road = scripted(
        RoutingEngine.OSRM,
        [
            make_route(DIRECT, engine=RoutingEngine.OSRM),
            make_route(NORTH, engine=RoutingEngine.OSRM),
        ],
        detour=make_route(SOUTH, engine=RoutingEngine.OSRM),
    )
    search = finder(FakeRouter(RoutingEngine.VALHALLA, broken), road).find(
        ORIGIN, DESTINATION, TRUCK
    )

    assert len(search.routes) == 3
    assert [notice.code for notice in search.notices] == [NoticeCode.TRUCK_ROUTER_UNAVAILABLE]


def test_long_trips_use_the_road_network_with_a_notice() -> None:
    road = scripted(RoutingEngine.OSRM, [make_route(DIRECT, engine=RoutingEngine.OSRM)])
    trip_m = haversine_m(ORIGIN, DESTINATION)
    search = finder(unused(RoutingEngine.VALHALLA), road, limit_m=trip_m - 1).find(
        ORIGIN, DESTINATION, TRUCK
    )

    codes = [notice.code for notice in search.notices]
    assert codes[0] is NoticeCode.GENERAL_ROAD_NETWORK
    assert NoticeCode.FEWER_ROUTES in codes  # no detour could be found
    assert search.routes[0].engine is RoutingEngine.OSRM


def test_road_router_supplements_a_short_truck_result() -> None:
    truck = scripted(RoutingEngine.VALHALLA, [make_route(DIRECT)])
    road = scripted(
        RoutingEngine.OSRM,
        [
            make_route(NORTH, engine=RoutingEngine.OSRM),
            make_route(SOUTH, engine=RoutingEngine.OSRM),
        ],
    )
    search = finder(truck, road).find(ORIGIN, DESTINATION, TRUCK)

    assert len(search.routes) == 3
    assert {route.engine for route in search.routes} == {RoutingEngine.VALHALLA, RoutingEngine.OSRM}
    assert [notice.code for notice in search.notices] == [NoticeCode.GENERAL_ROAD_NETWORK]


def test_route_not_found_propagates() -> None:
    def no_route(_call: RouterCall) -> list[DrivingRoute]:
        raise RouteNotFoundError("none", provider="valhalla")

    with pytest.raises(RouteNotFoundError):
        finder(FakeRouter(RoutingEngine.VALHALLA, no_route), unused(RoutingEngine.OSRM)).find(
            ORIGIN, DESTINATION, TRUCK
        )


def test_engine_responses_are_cached() -> None:
    truck = scripted(
        RoutingEngine.VALHALLA, [make_route(DIRECT), make_route(NORTH), make_route(SOUTH)]
    )
    route_finder = finder(truck, unused(RoutingEngine.OSRM))
    route_finder.find(ORIGIN, DESTINATION, TRUCK)
    route_finder.find(ORIGIN, DESTINATION, TruckProfile(gross_weight_lb=77_200))  # same bucket

    assert len(truck.calls) == 1
