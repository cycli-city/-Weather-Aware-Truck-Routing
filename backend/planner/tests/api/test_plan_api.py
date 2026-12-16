"""POST /api/v1/plan: contract, validation and error mapping."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any

import pytest
from django.test import Client

from planner.container import Services
from planner.providers.errors import (
    LocationNotRoutableError,
    RouteNotFoundError,
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)
from planner.tests.api.conftest import ApiValidator, failing_router

URL = "/api/v1/plan"
ORIGIN = {"lat": 40.0, "lon": -90.0, "label": "Origin, IL"}
DESTINATION = {"lat": 40.0, "lon": -88.0, "label": "Destination, IN"}


def body(departure: str, **overrides: Any) -> dict[str, Any]:
    return {
        "origin": ORIGIN,
        "destination": DESTINATION,
        "departure_time": departure,
        "load_weight_lb": 42_000,
        "checkpoint_interval_mi": 25,
        "hos_breaks": True,
        **overrides,
    }


def post(client: Client, payload: Any) -> Any:
    return client.post(URL, data=json.dumps(payload), content_type="application/json")


@pytest.mark.usefixtures("services")
class TestPlan:
    def test_success_matches_the_published_schema(
        self, client: Client, departure: str, assert_matches_schema: ApiValidator
    ) -> None:
        response = post(client, body(departure))

        assert response.status_code == 200
        data = response.json()
        assert_matches_schema("PlanResponse", data)
        assert [route["id"] for route in data["routes"]] == ["A", "B", "C"]
        assert sum(route["recommended"] for route in data["routes"]) == 1
        recommended = next(route for route in data["routes"] if route["recommended"])
        assert recommended["id"] == data["recommendation"]["route_id"]
        assert recommended["rank"] == 1
        assert data["inputs"]["origin"]["label"] == "Origin, IL"
        assert response.headers["X-Request-ID"]

    def test_checkpoints_and_path_are_consistent(self, client: Client, departure: str) -> None:
        route = post(client, body(departure, checkpoint_interval_mi=10)).json()["routes"][0]
        checkpoints = route["checkpoints"]

        gaps = [b["distance_mi"] - a["distance_mi"] for a, b in pairwise(checkpoints)]
        assert max(gaps) <= 10.0 + 1e-6
        assert checkpoints[-1]["distance_mi"] == route["distance_mi"]
        assert checkpoints[0]["span_start_mi"] == 0
        assert route["path"]["distance_m"][-1] == pytest.approx(
            route["distance_mi"] * 1609.344, abs=10
        )
        assert len(route["path"]["distance_m"]) == len(route["path"]["elapsed_s"])

    def test_place_queries_are_geocoded(self, client: Client, departure: str) -> None:
        payload = body(departure, origin={"query": "Chicago"}, destination={"query": "Denver"})
        data = post(client, payload).json()

        assert data["inputs"]["origin"]["label"] == "Chicago, IL"
        assert data["inputs"]["destination"]["label"] == "Denver, CO"

    def test_unknown_place(self, client: Client, departure: str) -> None:
        response = post(client, body(departure, destination={"query": "Atlantis"}))

        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "location_not_found"
        assert error["details"] == {"field": "destination"}

    def test_identical_endpoints(self, client: Client, departure: str) -> None:
        response = post(client, body(departure, destination=ORIGIN))
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_trip"


@pytest.mark.usefixtures("services")
@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"departure_time": "2026-12-16T15:00:00"}, "departure_time"),  # naive
        ({"departure_time": "2000-01-01T00:00:00Z"}, "departure_time"),  # past
        ({"departure_time": "2099-01-01T00:00:00Z"}, "departure_time"),  # beyond forecasts
        ({"checkpoint_interval_mi": 15}, "checkpoint_interval_mi"),
        ({"load_weight_lb": -1}, "load_weight_lb"),
        ({"load_weight_lb": 120_000}, "load_weight_lb"),
        ({"origin": {"lat": 40.0}}, "origin"),
        ({"origin": {}}, "origin"),
        ({"destination": {"lat": 95, "lon": 0}}, "destination"),
    ],
)
def test_validation_errors(
    client: Client, departure: str, overrides: dict[str, Any], field: str
) -> None:
    response = post(client, body(departure, **overrides))

    assert response.status_code == 400
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert field in error["details"]


@pytest.mark.usefixtures("services")
def test_malformed_json(client: Client) -> None:
    response = client.post(URL, data="{not json", content_type="application/json")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "parse_error"


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (RouteNotFoundError("No truck route.", provider="valhalla"), 422, "route_not_found"),
        (LocationNotRoutableError("Too far.", provider="valhalla"), 422, "location_not_routable"),
        (UpstreamUnavailableError("Down.", provider="osrm"), 503, "upstream_unavailable"),
    ],
)
def test_routing_failures_map_to_stable_codes(
    monkeypatch: pytest.MonkeyPatch,
    services: Services,
    client: Client,
    departure: str,
    error: Exception,
    status: int,
    code: str,
) -> None:
    finder = services.trip_planner._route_finder  # test seam
    monkeypatch.setattr(finder, "_truck_router", failing_router(error))
    monkeypatch.setattr(finder, "_road_router", failing_router(error))
    response = post(client, body(departure))

    assert response.status_code == status
    assert response.json()["error"]["code"] == code


def test_upstream_rate_limit_sets_retry_after(
    monkeypatch: pytest.MonkeyPatch, services: Services, client: Client, departure: str
) -> None:
    limited = UpstreamRateLimitedError("Busy.", provider="valhalla", retry_after_s=12.2)
    finder = services.trip_planner._route_finder  # test seam
    monkeypatch.setattr(finder, "_truck_router", failing_router(limited))
    monkeypatch.setattr(finder, "_road_router", failing_router(limited))
    response = post(client, body(departure))

    assert response.status_code == 503
    assert response.headers["Retry-After"] == "13"
    error = response.json()["error"]
    assert error["message"] == (
        "The truck routing service is receiving too many requests. Try again in a minute."
    )
    assert error["details"] == {"provider": "valhalla"}


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            UpstreamUnavailableError("osrm is unavailable (ConnectTimeout).", provider="osrm"),
            "The road routing service is not responding. Try again in a minute.",
        ),
        (
            UpstreamResponseError("Valhalla error 999 (HTTP 500): boom", provider="valhalla"),
            "The truck routing service sent an answer we could not use. Try again in a minute.",
        ),
        (
            UpstreamUnavailableError("down", provider="mystery"),
            "An external service is not responding. Try again in a minute.",
        ),
    ],
)
def test_infrastructure_failures_are_described_in_plain_language(
    monkeypatch: pytest.MonkeyPatch,
    services: Services,
    client: Client,
    departure: str,
    error: Exception,
    message: str,
) -> None:
    finder = services.trip_planner._route_finder  # test seam
    monkeypatch.setattr(finder, "_truck_router", failing_router(error))
    monkeypatch.setattr(finder, "_road_router", failing_router(error))

    assert post(client, body(departure)).json()["error"]["message"] == message


def test_unexpected_errors_do_not_leak_internals(
    monkeypatch: pytest.MonkeyPatch, services: Services, client: Client, departure: str
) -> None:
    def explode(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(services.trip_planner, "plan", explode)
    response = post(client, body(departure))

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "internal_error", "message": "Something went wrong on our side."}
    }


def test_departure_must_include_an_offset_message(client: Client) -> None:
    naive = (datetime.now(UTC) + timedelta(hours=2)).replace(tzinfo=None).isoformat()
    response = post(client, body(naive))
    assert "UTC offset" in response.json()["error"]["details"]["departure_time"][0]
