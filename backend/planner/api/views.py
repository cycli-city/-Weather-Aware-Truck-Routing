"""HTTP endpoints. Views stay thin: validate, delegate to a service, serialize."""

from __future__ import annotations

from typing import Any

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from planner.api.errors import LocationNotFoundError
from planner.api.serializers import (
    CorridorForecastSerializer,
    CorridorSerializer,
    ErrorSerializer,
    GeocodeQuerySerializer,
    GeocodeResponseSerializer,
    HealthSerializer,
    PlanResponseSerializer,
    PlanSerializer,
    RulesSerializer,
)
from planner.container import get_services
from planner.domain.geo import LatLon
from planner.domain.recommendation import WEATHER_AWARE_CRITERIA
from planner.domain.risk import SPEC_RULESET, RiskLevel
from planner.services.geocoding import GeocodingService
from planner.services.trip_planner import TripRequest, Waypoint

API_VERSION = "1.0.0"

_ERRORS = {
    400: OpenApiResponse(ErrorSerializer, description="Invalid request"),
    422: OpenApiResponse(ErrorSerializer, description="Valid request that cannot be planned"),
    429: OpenApiResponse(ErrorSerializer, description="Rate limited"),
    502: OpenApiResponse(ErrorSerializer, description="Upstream returned an invalid response"),
    503: OpenApiResponse(ErrorSerializer, description="Upstream unavailable or rate limited"),
}

_PLAN_EXAMPLE = OpenApiExample(
    "Chicago to Denver",
    value={
        "origin": {"query": "Chicago, IL"},
        "destination": {"lat": 39.7392, "lon": -104.9903, "label": "Denver, CO"},
        "departure_time": "2026-12-16T15:00:00Z",
        "load_weight_lb": 42000,
        "checkpoint_interval_mi": 25,
        "hos_breaks": True,
    },
    request_only=True,
)


class PlanView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "plan"

    @extend_schema(
        summary="Plan a trip",
        description=(
            "Finds up to three route options, samples the forecast at checkpoints every 10, 25 "
            "or 50 miles for the truck's estimated arrival time, classifies weather risk with "
            "load-aware rules and recommends the best route."
        ),
        request=PlanSerializer,
        responses={200: PlanResponseSerializer, **_ERRORS},
        examples=[_PLAN_EXAMPLE],
    )
    def post(self, request: Request) -> Response:
        serializer = PlanSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services = get_services()
        trip = TripRequest(
            origin=_resolve(data["origin"], "origin", services.geocoding),
            destination=_resolve(data["destination"], "destination", services.geocoding),
            departure=data["departure_time"],
            load_lb=data["load_weight_lb"],
            checkpoint_interval_mi=data["checkpoint_interval_mi"],
            hos_breaks=data["hos_breaks"],
        )
        plan = services.trip_planner.plan(trip)
        return Response(PlanResponseSerializer(plan).data)


class CorridorForecastView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "corridor"

    @extend_schema(
        summary="Weather heatmap along the trip corridor",
        description=(
            "Hourly frames (start + 0…48 h) of risk level, wind, rain and snow for a grid of "
            "cells within the corridor around the given routes, encoded as compact bytes."
        ),
        request=CorridorSerializer,
        responses={200: CorridorForecastSerializer, **_ERRORS},
    )
    def post(self, request: Request) -> Response:
        serializer = CorridorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        forecast = get_services().corridor_forecaster.forecast(
            data["routes"], start=data["start_time"], load_lb=data["load_weight_lb"]
        )
        return Response(CorridorForecastSerializer(forecast).data)


class GeocodeView(APIView):
    throttle_classes = (ScopedRateThrottle,)
    throttle_scope = "geocode"

    @extend_schema(
        summary="Search places",
        description="Cities and towns (also ZIP codes or 'lat, lon') in North America.",
        parameters=[GeocodeQuerySerializer],
        responses={200: GeocodeResponseSerializer, **_ERRORS},
    )
    def get(self, request: Request) -> Response:
        query = GeocodeQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        places = get_services().geocoding.search(
            query.validated_data["q"], limit=query.validated_data["limit"]
        )
        return Response(GeocodeResponseSerializer({"results": places}).data)


class RulesView(APIView):
    @extend_schema(
        summary="Risk rules",
        description="The risk table, load rules and recommendation priorities in effect.",
        responses={200: RulesSerializer},
    )
    def get(self, _request: Request) -> Response:
        return Response(RulesSerializer(rules_payload()).data)


class HealthView(APIView):
    @extend_schema(summary="Liveness check", responses={200: HealthSerializer})
    def get(self, _request: Request) -> Response:
        return Response({"status": "ok", "version": API_VERSION})


def rules_payload() -> dict[str, Any]:
    """The rule set in effect, shaped for :class:`RulesSerializer`."""
    ruleset = SPEC_RULESET
    return {
        "levels": [
            {"id": level.slug, "label": level.label, "score": int(level)} for level in RiskLevel
        ],
        "hazards": [ruleset.wind, ruleset.rain, ruleset.snow],
        "load_rules": ruleset.load_rules,
        "ranking_criteria": [spec.label for spec in WEATHER_AWARE_CRITERIA],
        "wind_metric": "Sustained wind speed at 10 m (gusts are shown for context).",
    }


def _resolve(location: dict[str, Any], field: str, geocoding: GeocodingService) -> Waypoint:
    """Turn a validated location input into a waypoint, geocoding a query if needed."""
    if "lat" in location:
        point = LatLon(location["lat"], location["lon"])
        label = location.get("label") or f"{point.lat:.4f}, {point.lon:.4f}"
        return Waypoint(point=point, label=label)
    query = location["query"]
    matches = geocoding.search(query, limit=1)
    if not matches:
        raise LocationNotFoundError(field, query)
    return Waypoint(point=matches[0].location, label=matches[0].label)
