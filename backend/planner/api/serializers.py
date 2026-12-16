"""Request validation and response serialization for the v1 API.

Conventions: every numeric field name carries its unit (``distance_mi``,
``wind_mph``, ``drive_time_s``) and instants are ISO-8601 strings in UTC.
Distances are kept in metres internally and converted to miles only here.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta
from typing import Any, Final

import numpy as np
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from planner.domain import polyline
from planner.domain.geo import Path
from planner.domain.hos import StopKind
from planner.domain.recommendation import Criterion, CriterionSpec, Recommendation
from planner.domain.risk import Hazard, RiskAssessment, RiskLevel
from planner.domain.route import RoutingEngine, VehicleProfile
from planner.domain.units import meters_to_miles
from planner.domain.weather_codes import describe_weather_code
from planner.services.corridor import MISSING_BYTE, CorridorForecast
from planner.services.notices import NoticeCode, NoticeSeverity
from planner.services.trip_planner import TripPlan

RISK_LEVEL_CHOICES: Final = [(level.slug, level.label) for level in RiskLevel]
HAZARD_CHOICES: Final = [(hazard.value, hazard.value.title()) for hazard in Hazard]
STOP_KIND_CHOICES: Final = [(kind.value, kind.value.title()) for kind in StopKind]
CRITERION_CHOICES: Final = [(criterion.value, criterion.value) for criterion in Criterion]
ENGINE_CHOICES: Final = [(engine.value, engine.value) for engine in RoutingEngine]
VEHICLE_PROFILE_CHOICES: Final = [(profile.value, profile.value) for profile in VehicleProfile]
NOTICE_CODE_CHOICES: Final = [(code.value, code.value) for code in NoticeCode]
NOTICE_SEVERITY_CHOICES: Final = [(severity.value, severity.value) for severity in NoticeSeverity]
CHECKPOINT_INTERVALS_MI: Final = (10, 25, 50)
MAX_LOAD_LB: Final = 80_000
DEPARTURE_GRACE: Final = timedelta(hours=1)
MAX_DEPARTURE_AHEAD: Final = timedelta(days=7)
MAX_ROUTE_POINTS: Final = 20_000

# Serializers read untyped JSON on input and duck-typed domain objects on output.
Serializer = serializers.Serializer[Any]

# Note on ``label = serializers.CharField()  # type: ignore[assignment]`` below:
# DRF's serializer metaclass moves declared fields off the class, so a field
# called "label" never shadows ``Field.label`` at runtime; the type stubs cannot
# see that, hence the narrowly scoped ignores.


# ---------------------------------------------------------------------------
# Custom fields
# ---------------------------------------------------------------------------
class AwareDateTimeField(serializers.DateTimeField):
    """ISO-8601 instant that must carry a UTC offset; naive times are ambiguous."""

    default_error_messages = {  # noqa: RUF012 - DRF convention
        "naive": "Include a UTC offset, e.g. 2026-12-16T15:00:00Z or -06:00.",
    }

    def to_internal_value(self, value: Any) -> datetime:
        if isinstance(value, str) and (parsed := parse_datetime(value)) and parsed.tzinfo is None:
            self.fail("naive")
        return super().to_internal_value(value)


@extend_schema_field(OpenApiTypes.DOUBLE)
class RoundedFloatField(serializers.Field[float, float, float, Any]):
    """Read-only number rounded to ``decimals`` places."""

    def __init__(self, *, decimals: int, **kwargs: Any) -> None:
        super().__init__(read_only=True, **kwargs)
        self.decimals = decimals

    def to_representation(self, value: float) -> float:
        return round(float(value), self.decimals)


@extend_schema_field(OpenApiTypes.INT)
class RoundedIntegerField(serializers.Field[float, float, int, Any]):
    """Read-only number rounded to the nearest integer (e.g. seconds)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(read_only=True, **kwargs)

    def to_representation(self, value: float) -> int:
        return round(float(value))


class MilesField(RoundedFloatField):
    """A distance held in metres, serialized as miles to 0.01 mi."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(decimals=2, **kwargs)

    def to_representation(self, value: float) -> float:
        return round(meters_to_miles(float(value)), self.decimals)


@extend_schema_field(serializers.ChoiceField(choices=RISK_LEVEL_CHOICES))
class RiskLevelField(serializers.Field[RiskLevel, str, str, Any]):
    """A :class:`RiskLevel` serialized by its slug (``"no_travel"``)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(read_only=True, **kwargs)

    def to_representation(self, value: RiskLevel) -> str:
        return RiskLevel(value).slug


class IntegerArrayField(serializers.ListField):
    """A numpy array serialized as a JSON list of rounded integers (fast path)."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(child=serializers.IntegerField(), read_only=True, **kwargs)

    def to_representation(self, data: Any) -> list[int]:
        rounded: list[int] = np.rint(np.asarray(data, dtype=np.float64)).astype(np.int64).tolist()
        return rounded


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
class LocationSerializer(Serializer):
    """Either exact coordinates (with an optional display label) or a place query."""

    lat = serializers.FloatField(min_value=-90.0, max_value=90.0, required=False)
    lon = serializers.FloatField(min_value=-180.0, max_value=180.0, required=False)
    label = serializers.CharField(max_length=120, required=False, allow_blank=True)  # type: ignore[assignment]
    query = serializers.CharField(max_length=120, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if ("lat" in attrs) != ("lon" in attrs):
            raise serializers.ValidationError("lat and lon must be provided together.")
        if "lat" not in attrs and not attrs.get("query"):
            raise serializers.ValidationError("Provide lat/lon or a place query.")
        return attrs


def _validate_trip_start(value: datetime) -> datetime:
    now = timezone.now()
    if value < now - DEPARTURE_GRACE:
        raise serializers.ValidationError("Departure time is in the past.")
    if value > now + MAX_DEPARTURE_AHEAD:
        raise serializers.ValidationError(
            "Departure must be within 7 days so the whole trip is inside the forecast horizon."
        )
    return value


class PlanSerializer(Serializer):
    origin = LocationSerializer()
    destination = LocationSerializer()
    departure_time = AwareDateTimeField()
    load_weight_lb = serializers.FloatField(min_value=0.0, max_value=MAX_LOAD_LB)
    checkpoint_interval_mi = serializers.ChoiceField(choices=CHECKPOINT_INTERVALS_MI)
    hos_breaks = serializers.BooleanField(default=True)

    def validate_departure_time(self, value: datetime) -> datetime:
        return _validate_trip_start(value)


class CorridorSerializer(Serializer):
    routes = serializers.ListField(
        child=serializers.CharField(max_length=400_000, trim_whitespace=False),
        min_length=1,
        max_length=3,
        help_text="Route geometries as polyline6 strings (as returned by the plan endpoint).",
    )
    start_time = AwareDateTimeField(help_text="Frame 0 of the heatmap (usually the departure).")
    load_weight_lb = serializers.FloatField(min_value=0.0, max_value=MAX_LOAD_LB)

    def validate_start_time(self, value: datetime) -> datetime:
        return _validate_trip_start(value)

    def validate_routes(self, value: list[str]) -> list[Path]:
        paths = []
        for encoded in value:
            try:
                points = polyline.decode(encoded, precision=6)
            except ValueError as exc:
                raise serializers.ValidationError("Invalid polyline6 geometry.") from exc
            if not 2 <= len(points) <= MAX_ROUTE_POINTS:
                raise serializers.ValidationError(
                    f"Each route must have between 2 and {MAX_ROUTE_POINTS} points."
                )
            if any(abs(lat) > 90.0 or abs(lon) > 180.0 for lat, lon in points):
                raise serializers.ValidationError("Route coordinates are out of range.")
            paths.append(Path.from_points(points))
        return paths


class GeocodeQuerySerializer(Serializer):
    q = serializers.CharField(max_length=120, trim_whitespace=True)
    limit = serializers.IntegerField(min_value=1, max_value=10, default=6)


# ---------------------------------------------------------------------------
# Plan response
# ---------------------------------------------------------------------------
class WaypointSerializer(Serializer):
    label = serializers.CharField()  # type: ignore[assignment]
    lat = RoundedFloatField(source="point.lat", decimals=6)
    lon = RoundedFloatField(source="point.lon", decimals=6)


class TripInputsSerializer(Serializer):
    origin = WaypointSerializer()
    destination = WaypointSerializer()
    departure_time = serializers.DateTimeField(source="departure")
    load_weight_lb = serializers.FloatField(source="load_lb")
    checkpoint_interval_mi = serializers.IntegerField()
    hos_breaks = serializers.BooleanField()


class WeatherConditionsSerializer(Serializer):
    wind_mph = RoundedFloatField(decimals=1)
    gust_mph = RoundedFloatField(decimals=1, allow_null=True)
    rain_in_hr = RoundedFloatField(decimals=3)
    snow_in_hr = RoundedFloatField(decimals=3)
    temperature_f = RoundedFloatField(decimals=1, allow_null=True)
    weather_code = serializers.IntegerField(allow_null=True)
    description = serializers.SerializerMethodField()

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_description(self, conditions: Any) -> str | None:
        return describe_weather_code(conditions.weather_code)


class HazardSerializer(Serializer):
    value = RoundedFloatField(decimals=3)
    level = RiskLevelField()
    table_level = RiskLevelField(help_text="Level from the risk table before load rules.")
    escalated_by_load = serializers.BooleanField()


class RiskAssessmentSerializer(Serializer):
    level = RiskLevelField()
    score = serializers.IntegerField(source="level", help_text="Risk score 0 (Low) – 4.")
    wind = HazardSerializer()
    rain = HazardSerializer()
    snow = HazardSerializer()
    drivers = serializers.SerializerMethodField()

    @extend_schema_field(serializers.ListField(child=serializers.ChoiceField(HAZARD_CHOICES)))
    def get_drivers(self, assessment: RiskAssessment) -> list[str]:
        return [hazard.hazard.value for hazard in assessment.drivers]


class CheckpointSerializer(Serializer):
    index = serializers.IntegerField(source="checkpoint.index")
    distance_mi = MilesField(source="checkpoint.distance_m")
    lat = RoundedFloatField(source="checkpoint.position.lat", decimals=5)
    lon = RoundedFloatField(source="checkpoint.position.lon", decimals=5)
    eta = serializers.DateTimeField(source="checkpoint.eta")
    elapsed_s = RoundedIntegerField(source="checkpoint.elapsed_s")
    span_start_mi = MilesField(source="checkpoint.span_start_m")
    span_end_mi = MilesField(source="checkpoint.span_end_m")
    road = serializers.CharField(source="checkpoint.road", allow_null=True)
    weather = WeatherConditionsSerializer(source="conditions", allow_null=True)
    risk = RiskAssessmentSerializer(source="assessment", allow_null=True)


class MilesByLevelSerializer(Serializer):
    low = serializers.FloatField()
    moderate = serializers.FloatField()
    high = serializers.FloatField()
    severe = serializers.FloatField()
    no_travel = serializers.FloatField()


class RiskProfileSerializer(Serializer):
    miles_by_level = serializers.SerializerMethodField()
    unknown_miles = RoundedFloatField(decimals=2)
    average_score = RoundedFloatField(decimals=3, allow_null=True)
    max_level = RiskLevelField(allow_null=True)

    @extend_schema_field(MilesByLevelSerializer)
    def get_miles_by_level(self, profile: Any) -> dict[str, float]:
        return {level.slug: round(miles, 2) for level, miles in profile.miles_by_level.items()}


class StopSerializer(Serializer):
    kind = serializers.ChoiceField(choices=STOP_KIND_CHOICES)
    lat = RoundedFloatField(source="position.lat", decimals=5)
    lon = RoundedFloatField(source="position.lon", decimals=5)
    distance_mi = MilesField(source="distance_m")
    starts_at = serializers.DateTimeField()
    ends_at = serializers.DateTimeField()


class PathSerializer(Serializer):
    """Simplified geometry with, per vertex, distance and time since departure."""

    polyline6 = serializers.SerializerMethodField()
    distance_m = IntegerArrayField()
    elapsed_s = IntegerArrayField()

    @extend_schema_field(OpenApiTypes.STR)
    def get_polyline6(self, motion: Any) -> str:
        return polyline.encode(zip(motion.lat.tolist(), motion.lon.tolist(), strict=True))


class RouteSerializer(Serializer):
    id = serializers.CharField(source="route_id")
    label = serializers.CharField()  # type: ignore[assignment]
    engine = serializers.ChoiceField(source="route.engine", choices=ENGINE_CHOICES)
    vehicle_profile = serializers.ChoiceField(
        source="route.profile", choices=VEHICLE_PROFILE_CHOICES
    )
    distance_mi = MilesField(source="route.distance_m")
    drive_time_s = RoundedIntegerField(source="route.drive_s")
    travel_time_s = RoundedIntegerField(source="travel_s")
    departure_time = serializers.DateTimeField(source="departure")
    arrival_time = serializers.DateTimeField(source="arrival")
    has_tolls = serializers.BooleanField(source="route.has_tolls", allow_null=True)
    rank = serializers.SerializerMethodField()
    recommended = serializers.SerializerMethodField()
    risk = RiskProfileSerializer(allow_null=True)
    stops = StopSerializer(many=True)
    path = PathSerializer(source="motion")
    checkpoints = CheckpointSerializer(many=True)

    def _ranking(self) -> tuple[str, ...]:
        ranking: tuple[str, ...] = self.context["ranking"]
        return ranking

    @extend_schema_field(OpenApiTypes.INT)
    def get_rank(self, route: Any) -> int:
        return self._ranking().index(route.route_id) + 1

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_recommended(self, route: Any) -> bool:
        return bool(self._ranking()[0] == route.route_id)


class CriterionRowSerializer(Serializer):
    key = serializers.ChoiceField(choices=CRITERION_CHOICES)
    label = serializers.CharField()  # type: ignore[assignment]
    unit = serializers.CharField()
    values = serializers.DictField(child=serializers.FloatField())
    best_route_ids = serializers.ListField(child=serializers.CharField())


class RecommendationSerializer(Serializer):
    route_id = serializers.CharField()
    ranking = serializers.ListField(child=serializers.CharField())
    compared_with = serializers.CharField(
        allow_null=True, help_text="The route the rationale contrasts the recommendation with."
    )
    decisive_criterion = serializers.ChoiceField(
        source="decisive", choices=CRITERION_CHOICES, allow_null=True
    )
    rationale = serializers.CharField()
    weather_aware = serializers.BooleanField()
    criteria = serializers.SerializerMethodField()

    @extend_schema_field(CriterionRowSerializer(many=True))
    def get_criteria(self, recommendation: Recommendation) -> list[dict[str, Any]]:
        return [_criterion_row(spec, recommendation) for spec in recommendation.criteria]


def _criterion_row(spec: CriterionSpec, recommendation: Recommendation) -> dict[str, Any]:
    raw = {score.route_id: score.values[spec.criterion] for score in recommendation.scores}
    best = min(spec.quantize(value) for value in raw.values())
    decimals = {"mi": 1, "score": 3, "s": 0}[spec.unit]
    return {
        "key": spec.criterion.value,
        "label": spec.label,
        "unit": spec.unit,
        "values": {route_id: round(value, decimals) for route_id, value in raw.items()},
        "best_route_ids": [rid for rid, value in raw.items() if spec.quantize(value) == best],
    }


class NoticeSerializer(Serializer):
    code = serializers.ChoiceField(choices=NOTICE_CODE_CHOICES)
    severity = serializers.ChoiceField(choices=NOTICE_SEVERITY_CHOICES)
    message = serializers.CharField()


class WeatherSamplingSerializer(Serializer):
    lattice_deg = serializers.FloatField(help_text="Forecast locations snap to this lattice.")
    locations = serializers.IntegerField()
    fetched_locations = serializers.IntegerField(help_text="Locations not served from cache.")


class PlanResponseSerializer(Serializer):
    plan_id = serializers.CharField()
    generated_at = serializers.DateTimeField()
    inputs = TripInputsSerializer(source="request")
    routes = serializers.SerializerMethodField()
    recommendation = RecommendationSerializer()
    notices = NoticeSerializer(many=True)
    weather_sampling = WeatherSamplingSerializer(source="weather", allow_null=True)

    @extend_schema_field(RouteSerializer(many=True))
    def get_routes(self, plan: TripPlan) -> Any:
        context = {"ranking": plan.recommendation.ranking}
        return RouteSerializer(plan.routes, many=True, context=context).data


# ---------------------------------------------------------------------------
# Corridor forecast response
# ---------------------------------------------------------------------------
class GridSerializer(Serializer):
    west = RoundedFloatField(decimals=6)
    south = RoundedFloatField(decimals=6)
    east = RoundedFloatField(decimals=6)
    north = RoundedFloatField(decimals=6)
    columns = serializers.IntegerField()
    rows = serializers.IntegerField()
    resolution_deg = serializers.FloatField()


class ChannelSerializer(Serializer):
    name = serializers.CharField(source="channel.name")
    unit = serializers.CharField(source="channel.unit")
    scale = serializers.FloatField(
        source="channel.scale", help_text="Physical value = byte × scale."
    )
    risk_levels = serializers.ListField(
        child=serializers.IntegerField(min_value=0, max_value=4),
        min_length=255,
        max_length=255,
        help_text=(
            "Risk level (0 = Low … 4 = No Travel) of each byte value 0–254 on its own, at the "
            "requested load. A cell's overall level is the maximum over its channels."
        ),
    )


class CorridorForecastSerializer(Serializer):
    start_time = serializers.DateTimeField(source="start")
    step_s = serializers.SerializerMethodField()
    frame_count = serializers.IntegerField()
    grid = GridSerializer()
    cells = serializers.SerializerMethodField(
        help_text="Base64 little-endian uint32 row-major indices of corridor cells in the grid."
    )
    channels = ChannelSerializer(many=True)
    frames = serializers.SerializerMethodField(
        help_text="Base64 uint8 array shaped [frame][cell][channel]."
    )
    missing_value = serializers.SerializerMethodField()
    radius_mi = MilesField(source="radius_m")
    fetched_locations = serializers.IntegerField()

    @extend_schema_field(OpenApiTypes.INT)
    def get_step_s(self, _forecast: CorridorForecast) -> int:
        return 3600

    @extend_schema_field(OpenApiTypes.STR)
    def get_cells(self, forecast: CorridorForecast) -> str:
        return base64.b64encode(forecast.grid.active.astype("<u4").tobytes()).decode("ascii")

    @extend_schema_field(OpenApiTypes.STR)
    def get_frames(self, forecast: CorridorForecast) -> str:
        return base64.b64encode(np.ascontiguousarray(forecast.frames).tobytes()).decode("ascii")

    @extend_schema_field(OpenApiTypes.INT)
    def get_missing_value(self, _forecast: CorridorForecast) -> int:
        return MISSING_BYTE


# ---------------------------------------------------------------------------
# Geocoding, rules, errors
# ---------------------------------------------------------------------------
class PlaceSerializer(Serializer):
    label = serializers.CharField()  # type: ignore[assignment]
    name = serializers.CharField()
    region = serializers.CharField(allow_null=True)
    country_code = serializers.CharField(allow_null=True)
    lat = RoundedFloatField(source="location.lat", decimals=6)
    lon = RoundedFloatField(source="location.lon", decimals=6)


class GeocodeResponseSerializer(Serializer):
    results = PlaceSerializer(many=True)


class RiskLevelInfoSerializer(Serializer):
    id = serializers.ChoiceField(choices=RISK_LEVEL_CHOICES)
    label = serializers.CharField()  # type: ignore[assignment]
    score = serializers.IntegerField()


class ThresholdSerializer(Serializer):
    level = RiskLevelField()
    value = serializers.FloatField()
    inclusive = serializers.BooleanField(help_text="True: value ≥ threshold; false: value >.")


class HazardRuleSerializer(Serializer):
    hazard = serializers.ChoiceField(choices=HAZARD_CHOICES)
    unit = serializers.CharField()
    thresholds = ThresholdSerializer(many=True)


class LoadRuleSerializer(Serializer):
    min_wind_mph = serializers.FloatField()
    max_wind_mph = serializers.FloatField(allow_null=True)
    min_load_lb = serializers.FloatField(allow_null=True)
    level = RiskLevelField()


class RulesSerializer(Serializer):
    levels = RiskLevelInfoSerializer(many=True)
    hazards = HazardRuleSerializer(many=True)
    load_rules = LoadRuleSerializer(many=True)
    ranking_criteria = serializers.ListField(child=serializers.CharField())
    wind_metric = serializers.CharField()


class ErrorDetailSerializer(Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    details = serializers.JSONField(required=False)


class ErrorSerializer(Serializer):
    error = ErrorDetailSerializer()


class HealthSerializer(Serializer):
    status = serializers.CharField()
    version = serializers.CharField()
