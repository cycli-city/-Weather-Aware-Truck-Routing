"""OSRM routing adapter (general road network).

Used for long-haul trips beyond the truck router's distance limit. OSRM routes
on the car network, so its routes carry ``VehicleProfile.CAR`` and the planner
applies a truck speed limit to their ETAs. Per-segment ``annotations`` give the
exact distance and duration of every geometry segment, so no time needs to be
estimated from maneuvers.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final

import numpy as np

from planner.domain import polyline
from planner.domain.geo import LatLon, Path
from planner.domain.road_names import normalize_road_name
from planner.domain.route import DrivingRoute, RoadSpan, RoutingEngine, VehicleProfile
from planner.providers.errors import (
    LocationNotRoutableError,
    RouteNotFoundError,
    UpstreamResponseError,
)
from planner.providers.http import HttpClient, json_body
from planner.providers.routing import TruckProfile

PROVIDER: Final = "osrm"


class OsrmRoutingProvider:
    def __init__(self, http: HttpClient, base_url: str) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")

    @property
    def engine(self) -> RoutingEngine:
        return RoutingEngine.OSRM

    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        vehicle: TruckProfile,  # noqa: ARG002 - OSRM's car profile has no vehicle options
        via: LatLon | None = None,
        alternatives: int = 2,
    ) -> list[DrivingRoute]:
        waypoints = [origin, *([via] if via else []), destination]
        coordinates = ";".join(f"{point.lon:.6f},{point.lat:.6f}" for point in waypoints)
        params = {
            "overview": "full",
            "geometries": "polyline6",
            "annotations": "distance,duration",
            "steps": "true",
            "alternatives": str(alternatives) if via is None and alternatives > 0 else "false",
        }
        response = self._http.get(
            f"{self._base_url}/route/v1/driving/{coordinates}", provider=PROVIDER, params=params
        )
        body = json_body(response, provider=PROVIDER)
        code = body.get("code") if isinstance(body, dict) else None
        if code == "Ok":
            return [parse_route(route) for route in body["routes"]]
        if code == "NoRoute":
            raise RouteNotFoundError("No road route connects these locations.", provider=PROVIDER)
        if code == "NoSegment":
            raise LocationNotRoutableError(
                "A location is too far from any road.", provider=PROVIDER
            )
        message = body.get("message", "") if isinstance(body, dict) else ""
        raise UpstreamResponseError(f"OSRM error {code}: {message}", provider=PROVIDER)


def parse_route(route: Mapping[str, Any]) -> DrivingRoute:
    """Convert one OSRM ``route`` into a :class:`DrivingRoute`."""
    try:
        points = polyline.decode(route["geometry"], precision=6)
        legs = route["legs"]
        segment_m = np.concatenate([leg["annotation"]["distance"] for leg in legs]).astype(float)
        segment_s = np.concatenate([leg["annotation"]["duration"] for leg in legs]).astype(float)
        steps = [step for leg in legs for step in leg["steps"]]
        total_m, total_s = float(route["distance"]), float(route["duration"])
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamResponseError(
            f"Unexpected OSRM route format: {exc!r}", provider=PROVIDER
        ) from exc
    if segment_m.size != len(points) - 1 or segment_s.size != segment_m.size:
        raise UpstreamResponseError(
            "OSRM annotations do not match the route geometry.", provider=PROVIDER
        )

    # Segment annotations exclude turn penalties, which the route totals include.
    # Spreading the difference in proportion to segment time makes the profile
    # end exactly at the engine's reported duration (and likewise for distance).
    if segment_s.sum() > 0.0:
        segment_s *= total_s / segment_s.sum()
    coordinates = np.asarray(points, dtype=np.float64)
    path = Path(coordinates[:, 0], coordinates[:, 1], np.concatenate(([0.0], np.cumsum(segment_m))))
    return DrivingRoute(
        path=path.scaled_to(total_m) if path.length_m > 0.0 else path,
        cum_drive_s=np.concatenate(([0.0], np.cumsum(segment_s))),
        engine=RoutingEngine.OSRM,
        profile=VehicleProfile.CAR,
        roads=_road_spans(steps),
    )


def _road_spans(steps: list[Mapping[str, Any]]) -> tuple[RoadSpan, ...]:
    """Named spans from OSRM steps (route shield ``ref`` preferred over street name)."""
    spans: list[RoadSpan] = []
    start_m = 0.0
    for step in steps:
        distance_m = float(step.get("distance", 0.0))
        raw_name = step.get("ref") or step.get("name") or ""
        if raw_name and distance_m > 0.0:
            name = normalize_road_name(raw_name)
            if spans and spans[-1].name == name and spans[-1].end_m == start_m:
                spans[-1] = RoadSpan(spans[-1].start_m, start_m + distance_m, name)
            else:
                spans.append(RoadSpan(start_m, start_m + distance_m, name))
        start_m += distance_m
    return tuple(spans)
