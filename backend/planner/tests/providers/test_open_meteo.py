"""Open-Meteo forecast and geocoding adapters, with recorded responses."""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import numpy as np
import pytest

from planner.domain.geo import LatLon
from planner.domain.places import Place, parse_coordinates, split_region_hint
from planner.providers.errors import UpstreamRateLimitedError, UpstreamResponseError
from planner.providers.open_meteo import OpenMeteoForecastProvider, OpenMeteoGeocodingProvider
from planner.tests.conftest import load_fixture
from planner.tests.providers.conftest import make_client

DAY = date(2026, 12, 16)
POINTS = [LatLon(41.88, -87.63), LatLon(40.5, -98.4), LatLon(39.74, -104.99)]


def forecast_provider(
    status: int, body: Any, seen: list[httpx.Request] | None = None, **headers: str
) -> OpenMeteoForecastProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(status, json=body, headers=headers)

    return OpenMeteoForecastProvider(make_client(handler), "https://meteo.test/v1/forecast")


class TestForecast:
    def test_parses_a_recorded_multi_location_response(self) -> None:
        recorded = load_fixture("open_meteo_forecast_3_locations.json")
        series = forecast_provider(200, recorded).hourly_forecasts(
            POINTS, first_day=DAY, last_day=DAY + timedelta(days=2)
        )

        assert len(series) == 3
        for forecast, raw in zip(series, recorded, strict=True):
            assert forecast.start == datetime(2026, 12, 16, tzinfo=UTC)
            assert forecast.hours == 72
            hourly = raw["hourly"]
            at = forecast.start + timedelta(hours=5)
            conditions = forecast.conditions_at(at)
            assert conditions is not None
            assert conditions.wind_mph == pytest.approx(hourly["wind_speed_10m"][5])
            assert conditions.rain_in_hr == pytest.approx(hourly["rain"][5] + hourly["showers"][5])
            assert conditions.snow_in_hr == pytest.approx(hourly["snowfall"][5])

    def test_single_location_response_is_an_object(self) -> None:
        recorded = load_fixture("open_meteo_forecast_single.json")
        series = forecast_provider(200, recorded).hourly_forecasts(
            POINTS[:1], first_day=DAY, last_day=DAY
        )

        assert series[0].hours == 24

    def test_metric_units_are_converted_to_rule_units(self) -> None:
        recorded = copy.deepcopy(load_fixture("open_meteo_forecast_single.json"))
        hourly, units = recorded["hourly"], recorded["hourly_units"]
        units.update(
            wind_speed_10m="km/h", wind_gusts_10m="km/h", rain="mm", showers="mm",
            snowfall="cm", temperature_2m="°C",
        )  # fmt: skip
        hourly["wind_speed_10m"] = [80.4672] * 24  # 50 mph
        hourly["rain"] = [12.7] * 24  # 0.5 in
        hourly["showers"] = [None] * 24  # missing showers count as none
        hourly["snowfall"] = [5.08] * 24  # 2 in
        hourly["temperature_2m"] = [0.0] * 24  # 32 °F

        conditions = (
            forecast_provider(200, recorded)
            .hourly_forecasts(POINTS[:1], first_day=DAY, last_day=DAY)[0]
            .conditions_at(datetime(2026, 12, 16, 6, tzinfo=UTC))
        )

        assert conditions is not None
        assert conditions.wind_mph == pytest.approx(50.0)
        assert conditions.rain_in_hr == pytest.approx(0.5)
        assert conditions.snow_in_hr == pytest.approx(2.0)
        assert conditions.temperature_f == pytest.approx(32.0)

    def test_unknown_unit_is_rejected(self) -> None:
        recorded = copy.deepcopy(load_fixture("open_meteo_forecast_single.json"))
        recorded["hourly_units"]["snowfall"] = "furlongs"
        with pytest.raises(UpstreamResponseError, match="furlongs"):
            forecast_provider(200, recorded).hourly_forecasts(
                POINTS[:1], first_day=DAY, last_day=DAY
            )

    def test_window_mismatch_is_rejected(self) -> None:
        recorded = load_fixture("open_meteo_forecast_single.json")
        with pytest.raises(UpstreamResponseError, match="window"):
            forecast_provider(200, recorded).hourly_forecasts(
                POINTS[:1], first_day=DAY, last_day=DAY + timedelta(days=1)
            )

    def test_location_count_mismatch_is_rejected(self) -> None:
        recorded = load_fixture("open_meteo_forecast_3_locations.json")
        with pytest.raises(UpstreamResponseError, match="received 3"):
            forecast_provider(200, recorded).hourly_forecasts(
                POINTS[:2], first_day=DAY, last_day=DAY + timedelta(days=2)
            )

    def test_request_is_a_form_post_in_rule_units(self) -> None:
        seen: list[httpx.Request] = []
        recorded = load_fixture("open_meteo_forecast_3_locations.json")
        forecast_provider(200, recorded, seen).hourly_forecasts(
            POINTS, first_day=DAY, last_day=DAY + timedelta(days=2)
        )

        form = {key: values[0] for key, values in parse_qs(seen[0].content.decode()).items()}
        assert seen[0].method == "POST"
        assert form["latitude"] == "41.8800,40.5000,39.7400"
        assert form["wind_speed_unit"] == "mph"
        assert form["precipitation_unit"] == "inch"
        assert (form["start_date"], form["end_date"]) == ("2026-12-16", "2026-12-18")
        assert "apikey" not in form

    def test_rejected_request_surfaces_the_reason(self) -> None:
        body = {"error": True, "reason": "Latitude must be in range of -90 to 90°."}
        with pytest.raises(UpstreamResponseError, match="Latitude must be"):
            forecast_provider(400, body).hourly_forecasts(POINTS[:1], first_day=DAY, last_day=DAY)

    def test_rate_limit(self) -> None:
        provider = forecast_provider(429, {"error": True, "reason": "Minutely API request limit"})
        with pytest.raises(UpstreamRateLimitedError):
            provider.hourly_forecasts(POINTS[:1], first_day=DAY, last_day=DAY)

    def test_batch_size_is_enforced(self) -> None:
        provider = forecast_provider(200, [])
        with pytest.raises(ValueError, match="points required"):
            provider.hourly_forecasts([LatLon(0, 0)] * 101, first_day=DAY, last_day=DAY)


def geocoder(body: Any, seen: list[httpx.Request] | None = None) -> OpenMeteoGeocodingProvider:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return httpx.Response(200, json=body)

    return OpenMeteoGeocodingProvider(make_client(handler), "https://geo.test/v1/search")


class TestGeocoding:
    def test_filters_to_allowed_countries_and_formats_labels(self) -> None:
        places = geocoder(load_fixture("open_meteo_geocoding_denv.json")).search(
            "Denv", limit=10, country_codes=["US", "CA", "MX"]
        )

        assert places[0].label == "Denver, CO"
        assert places[0].location == LatLon(39.73915, -104.9847)
        assert {place.country_code for place in places} == {"US"}  # AU and GB filtered out
        assert len(places) == 8

    def test_region_hint_moves_matching_places_first(self) -> None:
        seen: list[httpx.Request] = []
        places = geocoder(load_fixture("open_meteo_geocoding_denv.json"), seen).search(
            "Denver, PA", limit=3, country_codes=["US"]
        )

        assert places[0].label == "Denver, PA"
        assert seen[0].url.params["name"] == "Denver"
        assert seen[0].url.params["countryCode"] == "US"

    def test_no_results(self) -> None:
        assert (
            geocoder({"generationtime_ms": 0.1}).search("zzqxw", limit=5, country_codes=["US"])
            == []
        )

    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("Kansas City, MO", ("Kansas City", "MO")),
            ("kansas city mo", ("kansas city", "MO")),
            ("Chicago, Illinois", ("Chicago", "IL")),
            ("Salt Lake City", ("Salt Lake City", None)),
            ("Toronto ON", ("Toronto", "ON")),
            ("Lake Oz", ("Lake Oz", None)),
            ("80202", ("80202", None)),
        ],
    )
    def test_split_region_hint(self, query: str, expected: tuple[str, str | None]) -> None:
        assert split_region_hint(query) == expected

    def test_label_outside_the_us_includes_country(self) -> None:
        place = Place("Toronto", "Ontario", "CA", LatLon(43.7, -79.4), 2_600_000)
        assert place.label == "Toronto, ON, CA"

    def test_label_without_region_or_country(self) -> None:
        assert Place("41.87810, -87.62980", None, None, LatLon(41.8781, -87.6298)).label == (
            "41.87810, -87.62980"
        )

    @pytest.mark.parametrize(
        ("query", "expected"),
        [
            ("41.8781, -87.6298", LatLon(41.8781, -87.6298)),
            ("41.8781 -87.6298", LatLon(41.8781, -87.6298)),
            ("+39.7,-104.99", LatLon(39.7, -104.99)),
            ("95.0, 10.0", None),  # latitude out of range
            ("Chicago", None),
        ],
    )
    def test_parse_coordinates(self, query: str, expected: LatLon | None) -> None:
        assert parse_coordinates(query) == expected


def test_values_are_float_arrays_with_nan_for_missing() -> None:
    recorded = copy.deepcopy(load_fixture("open_meteo_forecast_single.json"))
    recorded["hourly"]["wind_gusts_10m"][3] = None
    series = forecast_provider(200, recorded).hourly_forecasts(
        POINTS[:1], first_day=DAY, last_day=DAY
    )[0]
    conditions = series.conditions_at(datetime(2026, 12, 16, 3, tzinfo=UTC))

    assert conditions is not None
    assert conditions.gust_mph is None
    assert np.isfinite(conditions.wind_mph)
