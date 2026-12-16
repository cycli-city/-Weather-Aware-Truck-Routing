"""Trip planning: routes → schedules → checkpoints → weather → risk → recommendation."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from planner.domain.assessment import CheckpointRisk, RiskProfile, assess_checkpoint, summarize_risk
from planner.domain.checkpoints import Checkpoint, place_checkpoints
from planner.domain.geo import LatLon, haversine_m
from planner.domain.hos import NO_HOS, DutySchedule, HosPolicy, StopKind, plan_duty_schedule
from planner.domain.motion import MotionProfile, build_motion_profile
from planner.domain.recommendation import Criterion, Recommendation, RouteScore, recommend
from planner.domain.risk import SPEC_RULESET, RiskLevel, RiskRuleset
from planner.domain.road_names import route_labels
from planner.domain.route import DrivingRoute
from planner.domain.timeline import stop_distances_m, stop_start_elapsed_s
from planner.domain.units import miles_to_meters
from planner.domain.weather import HourlyForecast
from planner.providers.errors import (
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)
from planner.providers.routing import TruckProfile
from planner.services.forecasts import (
    ForecastService,
    choose_lattice,
    floor_to_hour,
    snap_to_lattice,
)
from planner.services.notices import Notice, NoticeCode, NoticeSeverity
from planner.services.route_finder import RouteFinder

logger = logging.getLogger(__name__)

ROUTE_IDS: Final = "ABC"
MIN_TRIP_DISTANCE_M: Final = 1_609.344  # one mile
LEGAL_GROSS_WEIGHT_LB: Final = 80_000.0
_WEATHER_FAILURES = (UpstreamUnavailableError, UpstreamRateLimitedError, UpstreamResponseError)


class InvalidTripError(ValueError):
    """The request is well-formed but cannot be planned (e.g. identical endpoints)."""


@dataclass(frozen=True, slots=True)
class Waypoint:
    point: LatLon
    label: str


@dataclass(frozen=True, slots=True)
class TripRequest:
    origin: Waypoint
    destination: Waypoint
    departure: datetime
    load_lb: float
    checkpoint_interval_mi: int
    hos_breaks: bool


@dataclass(frozen=True, slots=True)
class ScheduledStop:
    kind: StopKind
    position: LatLon
    distance_m: float
    starts_at: datetime
    ends_at: datetime


@dataclass(frozen=True, slots=True)
class PlannedRoute:
    route_id: str
    label: str
    route: DrivingRoute
    schedule: DutySchedule
    stops: tuple[ScheduledStop, ...]
    checkpoints: tuple[CheckpointRisk, ...]
    risk: RiskProfile | None
    departure: datetime
    arrival: datetime
    motion: MotionProfile

    @property
    def travel_s(self) -> float:
        return (self.arrival - self.departure).total_seconds()


@dataclass(frozen=True, slots=True)
class WeatherSampling:
    lattice_deg: float
    locations: int
    fetched_locations: int


@dataclass(frozen=True, slots=True)
class TripPlan:
    plan_id: str
    request: TripRequest
    routes: tuple[PlannedRoute, ...]
    recommendation: Recommendation
    notices: tuple[Notice, ...]
    weather: WeatherSampling | None
    generated_at: datetime

    def route(self, route_id: str) -> PlannedRoute:
        return next(route for route in self.routes if route.route_id == route_id)


@dataclass(frozen=True, slots=True)
class _WeatherLookup:
    """Forecast series keyed by lattice point, plus the lattice used."""

    series: Mapping[LatLon, HourlyForecast]
    lattice_deg: float
    sampling: WeatherSampling

    def forecast_point(self, checkpoint: Checkpoint) -> LatLon:
        return snap_to_lattice(checkpoint.position, self.lattice_deg)


class TripPlanner:
    def __init__(
        self,
        *,
        route_finder: RouteFinder,
        forecast_service: ForecastService,
        tare_weight_lb: float,
        speed_limit_mps: float | None,
        weather_location_budget: int,
        ruleset: RiskRuleset = SPEC_RULESET,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._route_finder = route_finder
        self._forecasts = forecast_service
        self._tare_weight_lb = tare_weight_lb
        self._speed_limit_mps = speed_limit_mps
        self._weather_budget = weather_location_budget
        self._ruleset = ruleset
        self._clock = clock

    def plan(self, request: TripRequest) -> TripPlan:
        if haversine_m(request.origin.point, request.destination.point) < MIN_TRIP_DISTANCE_M:
            raise InvalidTripError("Origin and destination are less than a mile apart.")

        search = self._route_finder.find(
            request.origin.point, request.destination.point, self._vehicle(request.load_lb)
        )
        notices = list(search.notices)
        routes = [self._apply_speed_limit(route) for route in search.routes]
        policy = HosPolicy() if request.hos_breaks else NO_HOS
        schedules = [plan_duty_schedule(route.drive_s, policy) for route in routes]
        interval_m = miles_to_meters(request.checkpoint_interval_mi)
        checkpoint_sets = [
            place_checkpoints(
                route, interval_m=interval_m, departure=request.departure, schedule=schedule
            )
            for route, schedule in zip(routes, schedules, strict=True)
        ]

        weather = self._fetch_weather(checkpoint_sets, request.departure, notices)
        labels = route_labels([_road_usage(route) for route in routes])
        planned = [
            self._planned_route(
                route_id,
                label,
                route=route,
                schedule=schedule,
                checkpoints=checkpoints,
                weather=weather,
                request=request,
            )
            for route_id, label, route, schedule, checkpoints in zip(
                ROUTE_IDS, labels, routes, schedules, checkpoint_sets, strict=False
            )
        ]
        recommendation = recommend([_score(route) for route in planned])
        notices.extend(_risk_notices(planned))
        return TripPlan(
            plan_id=uuid.uuid4().hex[:12],
            request=request,
            routes=tuple(planned),
            recommendation=recommendation,
            notices=tuple(notices),
            weather=weather.sampling if weather else None,
            generated_at=self._clock(),
        )

    # -- steps -----------------------------------------------------------------
    def _vehicle(self, load_lb: float) -> TruckProfile:
        """Gross weight for routing restrictions: tare plus cargo, capped at the legal limit."""
        return TruckProfile(
            gross_weight_lb=min(self._tare_weight_lb + load_lb, LEGAL_GROSS_WEIGHT_LB)
        )

    def _apply_speed_limit(self, route: DrivingRoute) -> DrivingRoute:
        if self._speed_limit_mps is None:
            return route
        return route.with_speed_limit(self._speed_limit_mps)

    def _fetch_weather(
        self,
        checkpoint_sets: Sequence[Sequence[Checkpoint]],
        departure: datetime,
        notices: list[Notice],
    ) -> _WeatherLookup | None:
        checkpoints = [checkpoint for checkpoints in checkpoint_sets for checkpoint in checkpoints]
        lattice = choose_lattice((cp.position for cp in checkpoints), self._weather_budget)
        points = {snap_to_lattice(cp.position, lattice) for cp in checkpoints}
        last_eta = max(cp.eta for cp in checkpoints)
        try:
            result = self._forecasts.hourly(
                points, start=floor_to_hour(departure), end=last_eta + timedelta(hours=1)
            )
        except _WEATHER_FAILURES as exc:
            logger.warning("Weather unavailable: %s", exc)
            retry = getattr(exc, "retry_after_s", None)
            hint = f" Try again in about {round(retry)} s." if retry else " Try again shortly."
            notices.append(
                Notice(
                    NoticeCode.WEATHER_UNAVAILABLE,
                    NoticeSeverity.WARNING,
                    "Weather forecasts could not be retrieved, so routes are ranked by travel "
                    f"time only.{hint}",
                )
            )
            return None
        sampling = WeatherSampling(
            lattice_deg=lattice, locations=len(points), fetched_locations=result.fetched_locations
        )
        return _WeatherLookup(series=result.series, lattice_deg=lattice, sampling=sampling)

    def _planned_route(
        self,
        route_id: str,
        label: str,
        *,
        route: DrivingRoute,
        schedule: DutySchedule,
        checkpoints: Sequence[Checkpoint],
        weather: _WeatherLookup | None,
        request: TripRequest,
    ) -> PlannedRoute:
        assessed = tuple(self._assess(cp, weather, request.load_lb) for cp in checkpoints)
        return PlannedRoute(
            route_id=route_id,
            label=label,
            route=route,
            schedule=schedule,
            stops=_scheduled_stops(route, schedule, request.departure),
            checkpoints=assessed,
            risk=summarize_risk(assessed) if weather else None,
            departure=request.departure,
            arrival=request.departure + timedelta(seconds=round(schedule.total_elapsed_s)),
            motion=build_motion_profile(route, schedule),
        )

    def _assess(
        self, checkpoint: Checkpoint, weather: _WeatherLookup | None, load_lb: float
    ) -> CheckpointRisk:
        if weather is None:
            return CheckpointRisk(checkpoint, None, None, None)
        point = weather.forecast_point(checkpoint)
        conditions = weather.series[point].conditions_at(checkpoint.eta)
        return assess_checkpoint(
            checkpoint, conditions, load_lb=load_lb, forecast_point=point, ruleset=self._ruleset
        )


def _road_usage(route: DrivingRoute) -> dict[str, float]:
    usage: dict[str, float] = {}
    for span in route.roads:
        usage[span.name] = usage.get(span.name, 0.0) + (span.end_m - span.start_m)
    return usage


def _scheduled_stops(
    route: DrivingRoute, schedule: DutySchedule, departure: datetime
) -> tuple[ScheduledStop, ...]:
    distances = stop_distances_m(route, schedule)
    starts = stop_start_elapsed_s(schedule)
    stops = []
    for stop, distance_m, start_s in zip(schedule.stops, distances, starts, strict=True):
        starts_at = departure + timedelta(seconds=round(float(start_s)))
        stops.append(
            ScheduledStop(
                kind=stop.kind,
                position=route.path.position_at(float(distance_m)),
                distance_m=float(distance_m),
                starts_at=starts_at,
                ends_at=starts_at + timedelta(seconds=round(stop.duration_s)),
            )
        )
    return tuple(stops)


def _score(route: PlannedRoute) -> RouteScore:
    values: dict[Criterion, float] = {Criterion.TRAVEL_TIME: route.travel_s}
    if route.risk is not None and route.risk.average_score is not None:
        values[Criterion.NO_TRAVEL_MILES] = route.risk.miles(RiskLevel.NO_TRAVEL)
        values[Criterion.SEVERE_MILES] = route.risk.miles(RiskLevel.SEVERE)
        values[Criterion.HIGH_MILES] = route.risk.miles(RiskLevel.HIGH)
        values[Criterion.AVERAGE_RISK] = route.risk.average_score
    return RouteScore(route.route_id, values)


def _risk_notices(routes: Sequence[PlannedRoute]) -> list[Notice]:
    notices = []
    profiles = [route.risk for route in routes if route.risk is not None]
    if any(profile.unknown_miles > 0.0 for profile in profiles):
        notices.append(
            Notice(
                NoticeCode.PARTIAL_WEATHER,
                NoticeSeverity.INFO,
                "Part of the trip falls beyond the available forecast, so some checkpoints "
                "have no risk level and are excluded from the averages.",
            )
        )
    if profiles and all(profile.miles(RiskLevel.NO_TRAVEL) > 0.0 for profile in profiles):
        notices.append(
            Notice(
                NoticeCode.NO_SAFE_ROUTE,
                NoticeSeverity.WARNING,
                "Every route crosses No-Travel conditions at this departure time. Consider "
                "delaying departure; use the forecast slider to see when conditions improve.",
            )
        )
    return notices
