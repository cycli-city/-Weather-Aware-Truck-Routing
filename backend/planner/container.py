"""Composition root: builds the service graph once per process from settings.

Views ask for :func:`get_services`; tests construct services directly with fakes.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass

from django.core.cache import cache

from planner.conf import PlannerSettings, get_planner_settings
from planner.providers.http import HttpClient
from planner.providers.open_meteo import OpenMeteoForecastProvider, OpenMeteoGeocodingProvider
from planner.providers.osrm import OsrmRoutingProvider
from planner.providers.valhalla import ValhallaRoutingProvider
from planner.services.corridor import CorridorForecaster
from planner.services.forecasts import ForecastService
from planner.services.geocoding import GeocodingService
from planner.services.route_finder import RouteFinder
from planner.services.trip_planner import TripPlanner


@dataclass(frozen=True, slots=True)
class Services:
    settings: PlannerSettings
    trip_planner: TripPlanner
    corridor_forecaster: CorridorForecaster
    geocoding: GeocodingService


@functools.cache
def get_services() -> Services:
    settings = get_planner_settings()
    http = HttpClient(user_agent=settings.http_user_agent, timeout_s=settings.http_timeout_s)
    forecasts = ForecastService(
        OpenMeteoForecastProvider(
            http, settings.open_meteo_forecast_url, api_key=settings.open_meteo_api_key
        ),
        cache,
        ttl_s=settings.weather_cache_ttl_s,
    )
    route_finder = RouteFinder(
        truck_router=ValhallaRoutingProvider(http, settings.valhalla_url),
        road_router=OsrmRoutingProvider(http, settings.osrm_url),
        cache=cache,
        truck_max_distance_m=settings.valhalla_max_distance_m,
        cache_ttl_s=settings.route_cache_ttl_s,
    )
    return Services(
        settings=settings,
        trip_planner=TripPlanner(
            route_finder=route_finder,
            forecast_service=forecasts,
            tare_weight_lb=settings.truck_tare_weight_lb,
            speed_limit_mps=settings.truck_speed_limit_mps,
            weather_location_budget=settings.checkpoint_weather_location_budget,
        ),
        corridor_forecaster=CorridorForecaster(
            forecasts, radius_m=settings.corridor_radius_m, max_cells=settings.heatmap_cell_budget
        ),
        geocoding=GeocodingService(
            OpenMeteoGeocodingProvider(http, settings.open_meteo_geocoding_url),
            cache,
            ttl_s=settings.geocode_cache_ttl_s,
            country_codes=settings.geocoding_country_codes,
        ),
    )
