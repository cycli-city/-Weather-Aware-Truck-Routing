"""Finding three distinct route options, with caching and engine fallback.

Strategy, in order, until three distinct reasonable routes are found:

1. The truck router's own alternates (trips within its distance limit), or the
   general road router's alternatives (longer trips).
2. Detours through via points flanking the main route, using the same engine
   so travel times stay comparable.
3. If the truck router still came up short, the road router's routes.

Every candidate passes :func:`planner.domain.alternatives.select_distinct_routes`.
Engine responses are cached, so repeated plans (and the same trip at another
departure time) cost no upstream calls.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from planner.domain.alternatives import detour_via_points, select_distinct_routes
from planner.domain.geo import LatLon, haversine_m
from planner.domain.route import DrivingRoute
from planner.providers.errors import (
    DistanceLimitExceededError,
    ProviderError,
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)
from planner.providers.routing import RoutingProvider, TruckProfile
from planner.services.cache import Cache
from planner.services.concurrency import map_concurrently
from planner.services.notices import Notice, NoticeCode, NoticeSeverity

logger = logging.getLogger(__name__)

ROUTE_COUNT: Final = 3
_DETOUR_BATCH: Final = 2  # via requests issued together (politeness to public servers)
_WEIGHT_BUCKET_LB: Final = 1_000.0
_TRUCK_ROUTER_FAILURES = (
    DistanceLimitExceededError,
    UpstreamUnavailableError,
    UpstreamRateLimitedError,
    UpstreamResponseError,
)


@dataclass(frozen=True, slots=True)
class RouteSearch:
    routes: tuple[DrivingRoute, ...]  # fastest first
    notices: tuple[Notice, ...]


class RouteFinder:
    def __init__(
        self,
        *,
        truck_router: RoutingProvider,
        road_router: RoutingProvider,
        cache: Cache,
        truck_max_distance_m: float,
        cache_ttl_s: int,
    ) -> None:
        self._truck_router = truck_router
        self._road_router = road_router
        self._cache = cache
        self._truck_max_distance_m = truck_max_distance_m
        self._cache_ttl_s = cache_ttl_s

    def find(self, origin: LatLon, destination: LatLon, vehicle: TruckProfile) -> RouteSearch:
        notices: list[Notice] = []
        router = self._truck_router
        if haversine_m(origin, destination) > self._truck_max_distance_m:
            router = self._road_router
            notices.append(
                _general_network_notice(
                    "This trip is longer than the truck-routing service accepts, so routes "
                    "follow the general road network with truck speeds applied."
                )
            )

        try:
            candidates = self._routes(router, origin, destination, vehicle)
        except _TRUCK_ROUTER_FAILURES as exc:
            if router is not self._truck_router:
                raise
            logger.warning("Truck router failed (%s); falling back to road router.", exc)
            notices.append(
                Notice(
                    NoticeCode.TRUCK_ROUTER_UNAVAILABLE,
                    NoticeSeverity.WARNING,
                    "The truck-routing service is unavailable, so routes follow the general "
                    "road network with truck speeds applied. Check truck restrictions.",
                )
            )
            router = self._road_router
            candidates = self._routes(router, origin, destination, vehicle)

        selected = select_distinct_routes(candidates, limit=ROUTE_COUNT)
        selected = self._add_detours(router, vehicle, selected)
        if len(selected) < ROUTE_COUNT and router is self._truck_router:
            before = len(selected)
            selected = self._add_from_road_router(origin, destination, vehicle, selected)
            if len(selected) > before:
                notices.append(
                    _general_network_notice(
                        "The truck router found fewer than three distinct routes, so some "
                        "options follow the general road network with truck speeds applied."
                    )
                )
        if len(selected) < ROUTE_COUNT:
            notices.append(
                Notice(
                    NoticeCode.FEWER_ROUTES,
                    NoticeSeverity.INFO,
                    f"Only {len(selected)} distinct reasonable route(s) exist between these "
                    "locations.",
                )
            )
        ordered = tuple(sorted(selected, key=lambda route: route.drive_s))
        return RouteSearch(routes=ordered, notices=tuple(notices))

    # -- strategies ----------------------------------------------------------
    def _add_detours(
        self, router: RoutingProvider, vehicle: TruckProfile, selected: list[DrivingRoute]
    ) -> list[DrivingRoute]:
        if len(selected) >= ROUTE_COUNT or not selected:
            return selected
        main = selected[0]
        limit = self._truck_max_distance_m if router is self._truck_router else None
        vias = detour_via_points(main, max_total_crow_m=limit)
        origin, destination = main.path.start, main.path.end
        for start in range(0, len(vias), _DETOUR_BATCH):
            batch = vias[start : start + _DETOUR_BATCH]
            results = map_concurrently(
                lambda via: self._routes_or_none(router, origin, destination, vehicle, via),
                batch,
                max_workers=_DETOUR_BATCH,
            )
            detours = [route for routes in results if routes for route in routes]
            selected = select_distinct_routes(detours, limit=ROUTE_COUNT, selected=selected)
            if len(selected) >= ROUTE_COUNT:
                break
        return selected

    def _add_from_road_router(
        self,
        origin: LatLon,
        destination: LatLon,
        vehicle: TruckProfile,
        selected: list[DrivingRoute],
    ) -> list[DrivingRoute]:
        try:
            candidates = self._routes(self._road_router, origin, destination, vehicle)
        except ProviderError as exc:
            logger.warning("Road router could not add alternatives: %s", exc)
            return selected
        selected = select_distinct_routes(candidates, limit=ROUTE_COUNT, selected=selected)
        return self._add_detours(self._road_router, vehicle, selected)

    # -- engine access (cached) ----------------------------------------------
    def _routes(
        self,
        router: RoutingProvider,
        origin: LatLon,
        destination: LatLon,
        vehicle: TruckProfile,
        via: LatLon | None = None,
    ) -> list[DrivingRoute]:
        key = self._cache_key(router, origin, destination, vehicle, via)
        cached: list[DrivingRoute] | None = self._cache.get(key)
        if cached is not None:
            return cached
        routes = router.routes(origin, destination, vehicle=vehicle, via=via)
        self._cache.set(key, routes, self._cache_ttl_s)
        return routes

    def _routes_or_none(
        self,
        router: RoutingProvider,
        origin: LatLon,
        destination: LatLon,
        vehicle: TruckProfile,
        via: LatLon,
    ) -> list[DrivingRoute] | None:
        """A detour is optional: any failure just means this via point is unusable."""
        try:
            return self._routes(router, origin, destination, vehicle, via)
        except ProviderError as exc:
            logger.info("Detour via %s rejected: %s", via, exc)
            return None

    @staticmethod
    def _cache_key(
        router: RoutingProvider,
        origin: LatLon,
        destination: LatLon,
        vehicle: TruckProfile,
        via: LatLon | None,
    ) -> str:
        weight_bucket = round(vehicle.gross_weight_lb / _WEIGHT_BUCKET_LB)
        parts: Sequence[str] = (
            "routes:v1",
            router.engine.value,
            f"{origin.lat:.5f},{origin.lon:.5f}",
            f"{destination.lat:.5f},{destination.lon:.5f}",
            f"via={via.lat:.4f},{via.lon:.4f}" if via else "direct",
            f"w{weight_bucket}",
        )
        return ":".join(parts)


def _general_network_notice(message: str) -> Notice:
    return Notice(
        NoticeCode.GENERAL_ROAD_NETWORK,
        NoticeSeverity.INFO,
        f"{message} Check truck restrictions (low bridges, weight limits) along them.",
    )
