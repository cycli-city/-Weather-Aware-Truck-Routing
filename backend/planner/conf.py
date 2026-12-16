"""Typed, validated access to the ``PLANNER`` block of Django settings."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.conf import settings

from planner.domain.units import METERS_PER_KILOMETER, miles_to_meters, mph_to_meters_per_second


@dataclass(frozen=True, slots=True)
class PlannerSettings:
    http_user_agent: str
    http_timeout_s: float
    valhalla_url: str
    valhalla_max_distance_m: float
    osrm_url: str
    open_meteo_forecast_url: str
    open_meteo_geocoding_url: str
    open_meteo_api_key: str | None
    geocoding_country_codes: tuple[str, ...]
    checkpoint_weather_location_budget: int
    heatmap_cell_budget: int
    corridor_radius_m: float
    truck_speed_limit_mps: float | None
    truck_tare_weight_lb: float
    weather_cache_ttl_s: int
    route_cache_ttl_s: int
    geocode_cache_ttl_s: int

    @classmethod
    def from_mapping(cls, raw: dict[str, Any]) -> PlannerSettings:
        speed_limit_mph = float(raw["TRUCK_SPEED_LIMIT_MPH"])
        return cls(
            http_user_agent=raw["HTTP_USER_AGENT"],
            http_timeout_s=float(raw["HTTP_TIMEOUT_S"]),
            valhalla_url=raw["VALHALLA_URL"],
            valhalla_max_distance_m=float(raw["VALHALLA_MAX_DISTANCE_KM"]) * METERS_PER_KILOMETER,
            osrm_url=raw["OSRM_URL"],
            open_meteo_forecast_url=raw["OPEN_METEO_FORECAST_URL"],
            open_meteo_geocoding_url=raw["OPEN_METEO_GEOCODING_URL"],
            open_meteo_api_key=raw["OPEN_METEO_API_KEY"],
            geocoding_country_codes=tuple(code.upper() for code in raw["GEOCODING_COUNTRY_CODES"]),
            checkpoint_weather_location_budget=int(raw["CHECKPOINT_WEATHER_LOCATION_BUDGET"]),
            heatmap_cell_budget=int(raw["HEATMAP_CELL_BUDGET"]),
            corridor_radius_m=miles_to_meters(float(raw["CORRIDOR_RADIUS_MI"])),
            # 0 disables the governor (engine speeds are used as-is).
            truck_speed_limit_mps=(
                mph_to_meters_per_second(speed_limit_mph) if speed_limit_mph > 0 else None
            ),
            truck_tare_weight_lb=float(raw["TRUCK_TARE_WEIGHT_LB"]),
            weather_cache_ttl_s=int(raw["WEATHER_CACHE_TTL_S"]),
            route_cache_ttl_s=int(raw["ROUTE_CACHE_TTL_S"]),
            geocode_cache_ttl_s=int(raw["GEOCODE_CACHE_TTL_S"]),
        )


def get_planner_settings() -> PlannerSettings:
    return PlannerSettings.from_mapping(settings.PLANNER)
