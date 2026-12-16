"""User-facing notices explaining degraded or qualified results."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class NoticeCode(StrEnum):
    GENERAL_ROAD_NETWORK = "general_road_network"
    TRUCK_ROUTER_UNAVAILABLE = "truck_router_unavailable"
    FEWER_ROUTES = "fewer_routes"
    WEATHER_UNAVAILABLE = "weather_unavailable"
    PARTIAL_WEATHER = "partial_weather"
    NO_SAFE_ROUTE = "no_safe_route"


class NoticeSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"


@dataclass(frozen=True, slots=True)
class Notice:
    code: NoticeCode
    severity: NoticeSeverity
    message: str
