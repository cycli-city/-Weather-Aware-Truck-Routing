"""Route alternatives: reasonableness, distinctness and via-point placement."""

from __future__ import annotations

import pytest

from planner.domain.alternatives import (
    MAX_SLOWDOWN_RATIO,
    detour_via_points,
    select_distinct_routes,
)
from planner.domain.geo import haversine_m
from planner.tests.factories import make_route

DIRECT = [(40.0, -90.0), (40.0, -88.0)]
NORTHERN = [(40.0, -90.0), (40.4, -89.0), (40.0, -88.0)]
SOUTHERN = [(40.0, -90.0), (39.6, -89.0), (40.0, -88.0)]


def test_keeps_fast_distinct_routes_fastest_first() -> None:
    direct, north, south = make_route(DIRECT), make_route(NORTHERN), make_route(SOUTHERN)
    selected = select_distinct_routes([south, north, direct], limit=3)

    assert selected[0] is direct
    assert set(map(id, selected)) == {id(direct), id(north), id(south)}


def test_rejects_near_duplicates() -> None:
    direct = make_route(DIRECT)
    twin = make_route(DIRECT, speed_mph=59.0)  # same road, marginally slower
    assert select_distinct_routes([direct, twin], limit=3) == [direct]


def test_rejects_unreasonably_slow_routes() -> None:
    direct = make_route(DIRECT, speed_mph=60.0)
    crawl = make_route(NORTHERN, speed_mph=60.0 / (MAX_SLOWDOWN_RATIO + 0.1))
    assert select_distinct_routes([direct, crawl], limit=3) == [direct]


def test_rejects_out_and_back_detours() -> None:
    direct = make_route(DIRECT)
    # Leaves the corridor 40 km north and returns on the same road.
    spur = make_route([(40.0, -90.0), (40.0, -89.0), (40.36, -89.0), (40.0, -89.0), (40.0, -88.0)])
    assert select_distinct_routes([direct, spur], limit=3) == [direct]


def test_respects_limit_and_existing_selection() -> None:
    direct, north, south = make_route(DIRECT), make_route(NORTHERN), make_route(SOUTHERN)
    selected = select_distinct_routes([north, south], limit=2, selected=[direct])
    assert selected in ([direct, north], [direct, south])


def test_via_points_flank_the_route_at_the_midpoint_first() -> None:
    main = make_route([(40.0, -100.0), (40.0, -90.0)])  # ~850 km due east
    points = detour_via_points(main)

    assert len(points) == 6
    first_pair = sorted(points[:2], key=lambda point: point.lat)
    south, north = first_pair
    assert north.lat > 40.5
    assert south.lat < 39.5
    assert north.lon == pytest.approx(-95.0, abs=0.05)
    # 18% of the trip length, i.e. ~153 km, either side of the midpoint.
    midpoint = main.path.position_at(main.distance_m / 2)
    for via in first_pair:
        assert haversine_m(via, midpoint) == pytest.approx(0.18 * main.distance_m, rel=0.02)


def test_via_points_respect_an_engine_distance_budget() -> None:
    main = make_route([(40.0, -100.0), (40.0, -90.0)])
    origin, destination = main.path.start, main.path.end
    budget = haversine_m(origin, destination) + 20_000.0  # only 20 km of slack
    points = detour_via_points(main, max_total_crow_m=budget)

    assert points
    for via in points:
        assert haversine_m(origin, via) + haversine_m(via, destination) <= budget + 1.0


def test_no_via_points_without_slack() -> None:
    main = make_route([(40.0, -100.0), (40.0, -90.0)])
    budget = haversine_m(main.path.start, main.path.end)
    assert detour_via_points(main, max_total_crow_m=budget) == []
