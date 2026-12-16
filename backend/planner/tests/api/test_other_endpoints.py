"""Corridor forecast, geocoding, rules, health, schema and throttling endpoints."""

from __future__ import annotations

import base64
import json
from io import StringIO
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from django.core.management import call_command
from django.test import Client
from rest_framework.throttling import ScopedRateThrottle

from planner.domain import polyline
from planner.tests.api.conftest import ApiValidator

ROUTE = polyline.encode([(40.0, -90.0), (40.0, -89.0), (40.0, -88.0)])


def post(client: Client, url: str, payload: Any) -> Any:
    return client.post(url, data=json.dumps(payload), content_type="application/json")


@pytest.mark.usefixtures("services")
class TestCorridorForecast:
    URL = "/api/v1/corridor-forecast"

    def test_frames_decode_to_the_documented_layout(
        self, client: Client, departure: str, assert_matches_schema: ApiValidator
    ) -> None:
        response = post(
            client, self.URL, {"routes": [ROUTE], "start_time": departure, "load_weight_lb": 1000}
        )

        assert response.status_code == 200
        data = response.json()
        assert_matches_schema("CorridorForecast", data)
        cells = np.frombuffer(base64.b64decode(data["cells"]), dtype="<u4")
        frames = np.frombuffer(base64.b64decode(data["frames"]), dtype=np.uint8)
        assert data["frame_count"] == 49
        assert frames.size == 49 * cells.size * len(data["channels"])
        assert cells.max() < data["grid"]["columns"] * data["grid"]["rows"]
        assert [channel["name"] for channel in data["channels"]] == [
            "wind_mph", "rain_in_hr", "snow_in_hr",
        ]  # fmt: skip
        assert all(len(channel["risk_levels"]) == 255 for channel in data["channels"])

    @pytest.mark.parametrize(
        "routes",
        [[], ["!!not-a-polyline"], [polyline.encode([(40.0, -90.0)])], [ROUTE] * 4],
    )
    def test_invalid_routes_are_rejected(
        self, client: Client, departure: str, routes: list[str]
    ) -> None:
        response = post(
            client, self.URL, {"routes": routes, "start_time": departure, "load_weight_lb": 0}
        )
        assert response.status_code == 400
        assert "routes" in response.json()["error"]["details"]


@pytest.mark.usefixtures("services")
class TestGeocode:
    def test_search(self, client: Client, assert_matches_schema: ApiValidator) -> None:
        response = client.get("/api/v1/geocode", {"q": "chi"})

        assert response.status_code == 200
        assert_matches_schema("GeocodeResponse", response.json())
        assert response.json()["results"][0]["label"] == "Chicago, IL"

    def test_coordinates_are_echoed_without_lookup(self, client: Client) -> None:
        results = client.get("/api/v1/geocode", {"q": "41.8781, -87.6298"}).json()["results"]
        assert results[0]["lat"] == 41.8781
        assert results[0]["country_code"] is None

    def test_short_query_returns_nothing(self, client: Client) -> None:
        assert client.get("/api/v1/geocode", {"q": "c"}).json() == {"results": []}

    def test_missing_query(self, client: Client) -> None:
        response = client.get("/api/v1/geocode")
        assert response.status_code == 400


def test_rules_expose_the_specification(
    client: Client, assert_matches_schema: ApiValidator
) -> None:
    data = client.get("/api/v1/rules").json()

    assert_matches_schema("Rules", data)
    wind = next(rule for rule in data["hazards"] if rule["hazard"] == "wind")
    assert [(t["level"], t["value"], t["inclusive"]) for t in wind["thresholds"]] == [
        ("moderate", 25.0, True), ("high", 35.0, True), ("severe", 45.0, True),
        ("no_travel", 55.0, True),
    ]  # fmt: skip
    rain = next(rule for rule in data["hazards"] if rule["hazard"] == "rain")
    assert [t["inclusive"] for t in rain["thresholds"]] == [True, False, False, False]
    assert {
        (rule["min_wind_mph"], rule["max_wind_mph"], rule["min_load_lb"], rule["level"])
        for rule in data["load_rules"]
    } == {
        (55.0, None, None, "no_travel"),
        (45.0, 55.0, 30000.0, "no_travel"),
        (35.0, 45.0, 40000.0, "severe"),
    }
    assert data["ranking_criteria"][0] == "No-Travel miles"


def test_health(client: Client) -> None:
    response = client.get("/api/v1/health")
    assert response.json() == {"status": "ok", "version": "1.0.0"}


def test_responses_carry_security_headers(client: Client) -> None:
    headers = client.get("/api/v1/health").headers

    policy = headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy
    assert "script-src 'self';" in policy  # no inline or remote scripts
    assert "frame-ancestors 'none'" in policy
    assert "geolocation=()" in headers["Permissions-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"


def test_api_docs_are_exempt_from_the_content_security_policy(client: Client) -> None:
    """Swagger UI is loaded from a CDN, which the app's policy would block."""
    response = client.get("/api/docs/")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers


def test_request_id_is_echoed_when_safe(client: Client) -> None:
    assert (
        client.get("/api/v1/health", HTTP_X_REQUEST_ID="abc-123").headers["X-Request-ID"]
        == "abc-123"
    )
    forged = client.get("/api/v1/health", HTTP_X_REQUEST_ID="bad\nINFO forged").headers[
        "X-Request-ID"
    ]
    assert forged != "bad\nINFO forged"
    assert len(forged) == 16


def test_unknown_api_route_is_json_404(client: Client) -> None:
    response = client.get("/api/v1/nope")
    assert response.status_code == 404


def test_openapi_schema_is_valid_without_warnings(tmp_path: Path) -> None:
    target = tmp_path / "openapi.yaml"
    call_command(
        "spectacular", "--validate", "--fail-on-warn", "--file", str(target), stdout=StringIO()
    )
    assert "PlanResponse" in target.read_text()


@pytest.mark.usefixtures("services")
def test_throttling_returns_429_with_retry_after(
    monkeypatch: pytest.MonkeyPatch, client: Client
) -> None:
    monkeypatch.setattr(ScopedRateThrottle, "THROTTLE_RATES", {"geocode": "2/minute"})
    statuses = [client.get("/api/v1/geocode", {"q": "chi"}).status_code for _ in range(3)]

    assert statuses == [200, 200, 429]
    limited = client.get("/api/v1/geocode", {"q": "chi"})
    assert limited.json()["error"]["code"] == "rate_limited"
    assert int(limited.headers["Retry-After"]) > 0
