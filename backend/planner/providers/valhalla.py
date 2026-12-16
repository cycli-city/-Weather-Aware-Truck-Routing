"""Valhalla routing adapter (truck costing).

Valhalla's ``truck`` costing honours weight, height, width and length
restrictions, and returns up to two alternates. Each maneuver reports its time
and the slice of the route shape it covers; the time is spread over that slice
in proportion to segment length, giving a per-vertex driving-time profile.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from planner.domain import polyline
from planner.domain.geo import LatLon, Path, haversine_m_array
from planner.domain.road_names import normalize_road_name
from planner.domain.route import DrivingRoute, RoadSpan, RoutingEngine, VehicleProfile
from planner.domain.units import METERS_PER_KILOMETER, pounds_to_metric_tons
from planner.providers.errors import (
    DistanceLimitExceededError,
    LocationNotRoutableError,
    ProviderError,
    RouteNotFoundError,
    UpstreamResponseError,
)
from planner.providers.http import HttpClient, json_body
from planner.providers.routing import TruckProfile

PROVIDER: Final = "valhalla"

# https://valhalla.github.io/valhalla/api/turn-by-turn/api-reference/#http-status-codes-and-conditions
_NO_PATH: Final = 442
_NO_SUITABLE_EDGES: Final = 171
_DISTANCE_LIMIT: Final = 154
# Via points snap to primary roads or better, so detours follow real highways.
_VIA_SEARCH_FILTER: Final = {"min_road_class": "primary"}
_VIA_SEARCH_CUTOFF_M: Final = 50_000


FloatArray = NDArray[np.float64]


class _Maneuver(NamedTuple):
    """The parts of a Valhalla maneuver this adapter uses (shape indices are route-wide)."""

    begin: int
    end: int
    time_s: float
    street: str | None


class ValhallaRoutingProvider:
    def __init__(self, http: HttpClient, base_url: str) -> None:
        self._http = http
        self._url = f"{base_url.rstrip('/')}/route"

    @property
    def engine(self) -> RoutingEngine:
        return RoutingEngine.VALHALLA

    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        vehicle: TruckProfile,
        via: LatLon | None = None,
        alternatives: int = 2,
    ) -> list[DrivingRoute]:
        payload = build_request(origin, destination, vehicle, via=via, alternatives=alternatives)
        response = self._http.post(self._url, provider=PROVIDER, json=payload)
        body = json_body(response, provider=PROVIDER)
        if response.status_code != 200:
            raise _error_from(body, response.status_code)
        trips = [body["trip"], *(alternate["trip"] for alternate in body.get("alternates", []))]
        return [parse_trip(trip) for trip in trips]


def build_request(
    origin: LatLon,
    destination: LatLon,
    vehicle: TruckProfile,
    *,
    via: LatLon | None,
    alternatives: int,
) -> dict[str, Any]:
    locations: list[dict[str, Any]] = [_location(origin, "break")]
    if via is not None:
        locations.append(
            {
                **_location(via, "through"),
                "search_filter": _VIA_SEARCH_FILTER,
                "search_cutoff": _VIA_SEARCH_CUTOFF_M,
            }
        )
    locations.append(_location(destination, "break"))
    payload: dict[str, Any] = {
        "locations": locations,
        "costing": "truck",
        "costing_options": {
            "truck": {
                "weight": round(pounds_to_metric_tons(vehicle.gross_weight_lb), 2),
                "height": vehicle.height_m,
                "width": vehicle.width_m,
                "length": vehicle.length_m,
            }
        },
        "directions_type": "maneuvers",
        "units": "kilometers",
    }
    if via is None and alternatives > 0:  # Valhalla only supports alternates for 2 locations
        payload["alternates"] = alternatives
    return payload


def parse_trip(trip: Mapping[str, Any]) -> DrivingRoute:
    """Convert one Valhalla ``trip`` into a :class:`DrivingRoute`."""
    try:
        legs = trip["legs"]
        summary = trip["summary"]
        lat, lon, maneuvers = _concatenate_legs(legs)
        length_m = float(summary["length"]) * METERS_PER_KILOMETER
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamResponseError(
            f"Unexpected Valhalla trip format: {exc!r}", provider=PROVIDER
        ) from exc

    segment_m = haversine_m_array(lat[:-1], lon[:-1], lat[1:], lon[1:])
    segment_s = _distribute_maneuver_times(segment_m, maneuvers)
    path = Path(lat, lon).scaled_to(length_m)
    return DrivingRoute(
        path=path,
        cum_drive_s=np.concatenate(([0.0], np.cumsum(segment_s))),
        engine=RoutingEngine.VALHALLA,
        profile=VehicleProfile.TRUCK,
        roads=_road_spans(path, maneuvers),
        has_tolls=bool(summary.get("has_toll", False)),
        has_ferry=bool(summary.get("has_ferry", False)),
    )


def _location(point: LatLon, kind: str) -> dict[str, Any]:
    return {"lat": round(point.lat, 6), "lon": round(point.lon, 6), "type": kind}


def _concatenate_legs(
    legs: Sequence[Mapping[str, Any]],
) -> tuple[FloatArray, FloatArray, list[_Maneuver]]:
    """Join leg shapes (dropping duplicated junction points) and re-index maneuvers."""
    points: list[tuple[float, float]] = []
    maneuvers: list[_Maneuver] = []
    for leg in legs:
        shape = polyline.decode(leg["shape"], precision=6)
        offset = max(len(points) - 1, 0)  # the leg starts where the previous one ended
        points.extend(shape if not points else shape[1:])
        for maneuver in leg["maneuvers"]:
            names = maneuver.get("street_names") or []
            maneuvers.append(
                _Maneuver(
                    begin=offset + int(maneuver["begin_shape_index"]),
                    end=offset + int(maneuver["end_shape_index"]),
                    time_s=float(maneuver["time"]),
                    street=names[0] if names else None,
                )
            )
    if len(points) < 2:
        raise ValueError("route shape has fewer than two points")
    coordinates = np.asarray(points, dtype=np.float64)
    return coordinates[:, 0], coordinates[:, 1], maneuvers


def _distribute_maneuver_times(segment_m: FloatArray, maneuvers: Sequence[_Maneuver]) -> FloatArray:
    """Spread each maneuver's time over its shape segments in proportion to length."""
    segment_s = np.zeros(segment_m.size)
    for maneuver in maneuvers:
        if maneuver.end <= maneuver.begin:  # zero-length maneuvers (e.g. "arrive")
            continue
        lengths = segment_m[maneuver.begin : maneuver.end]
        total = float(lengths.sum())
        shares = lengths / total if total > 0.0 else np.full(lengths.size, 1.0 / lengths.size)
        segment_s[maneuver.begin : maneuver.end] += maneuver.time_s * shares
    return segment_s


def _road_spans(path: Path, maneuvers: Sequence[_Maneuver]) -> tuple[RoadSpan, ...]:
    """Named spans along the route, merging consecutive maneuvers on the same road."""
    spans: list[RoadSpan] = []
    for maneuver in maneuvers:
        if maneuver.street is None or maneuver.end <= maneuver.begin:
            continue
        name = normalize_road_name(maneuver.street)
        start_m, end_m = float(path.cum_m[maneuver.begin]), float(path.cum_m[maneuver.end])
        if spans and spans[-1].name == name and spans[-1].end_m == start_m:
            spans[-1] = RoadSpan(spans[-1].start_m, end_m, name)
        else:
            spans.append(RoadSpan(start_m, end_m, name))
    return tuple(spans)


def _error_from(body: Any, status_code: int) -> ProviderError:
    code = body.get("error_code") if isinstance(body, dict) else None
    message = body.get("error", "") if isinstance(body, dict) else ""
    if code == _NO_PATH:
        return RouteNotFoundError("No truck route connects these locations.", provider=PROVIDER)
    if code == _NO_SUITABLE_EDGES:
        return LocationNotRoutableError(
            "A location is too far from any road a truck may use.", provider=PROVIDER
        )
    if code == _DISTANCE_LIMIT:
        return DistanceLimitExceededError(message or "Trip too long.", provider=PROVIDER)
    return UpstreamResponseError(
        f"Valhalla error {code} (HTTP {status_code}): {message}", provider=PROVIDER
    )
