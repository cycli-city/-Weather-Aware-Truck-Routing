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


def retry_hint(retry_after_s: float | None) -> str:
    """A human sentence for "when to try again", from a provider's retry delay."""
    if retry_after_s is None or retry_after_s <= 90:
        return "Try again in a minute."
    if retry_after_s <= 3600:
        return f"Try again in about {round(retry_after_s / 60)} minutes."
    return "The provider's quota is exhausted for now; try again later."
