"""Open-Meteo adapters: hourly forecasts and place-name geocoding.

Forecasts are requested in the rule units (mph, inches, °F), but values are
converted according to the units each response *declares* in ``hourly_units``,
so a change on the provider side can never silently corrupt risk levels: an
unknown unit is a hard error instead.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from planner.domain.geo import LatLon
from planner.domain.units import (
    CENTIMETERS_PER_INCH,
    KMH_PER_MPH,
    KNOTS_PER_MPH,
    METERS_PER_SECOND_PER_MPH,
    MILLIMETERS_PER_INCH,
)
from planner.domain.weather import HourlyForecast
from planner.providers.errors import UpstreamResponseError
from planner.providers.http import HttpClient, json_body

FloatArray = NDArray[np.float64]

FORECAST_PROVIDER: Final = "open-meteo"
GEOCODING_PROVIDER: Final = "open-meteo-geocoding"

HOURLY_VARIABLES: Final = (
    "wind_speed_10m",
    "wind_gusts_10m",
    "rain",
    "showers",
    "snowfall",
    "temperature_2m",
    "weather_code",
)

_SPEED_TO_MPH: Final[Mapping[str, float]] = {
    "mp/h": 1.0,
    "mph": 1.0,
    "km/h": 1.0 / KMH_PER_MPH,
    "m/s": 1.0 / METERS_PER_SECOND_PER_MPH,
    "kn": 1.0 / KNOTS_PER_MPH,
}
_PRECIPITATION_TO_INCHES: Final[Mapping[str, float]] = {
    "inch": 1.0,
    "mm": 1.0 / MILLIMETERS_PER_INCH,
}
_SNOWFALL_TO_INCHES: Final[Mapping[str, float]] = {
    "inch": 1.0,
    "cm": 1.0 / CENTIMETERS_PER_INCH,
}


def _fahrenheit(values: FloatArray) -> FloatArray:
    return values


def _celsius_to_fahrenheit(values: FloatArray) -> FloatArray:
    return values * 9.0 / 5.0 + 32.0


_TEMPERATURE_TO_F: Final[Mapping[str, Callable[[FloatArray], FloatArray]]] = {
    "°F": _fahrenheit,
    "°C": _celsius_to_fahrenheit,
}


class OpenMeteoForecastProvider:
    """Batched hourly forecasts for many locations in a single request."""

    max_locations_per_request: Final = 100

    def __init__(self, http: HttpClient, url: str, *, api_key: str | None = None) -> None:
        self._http = http
        self._url = url
        self._api_key = api_key

    def hourly_forecasts(
        self, points: Sequence[LatLon], *, first_day: date, last_day: date
    ) -> list[HourlyForecast]:
        """Whole-UTC-day hourly series for each point, in input order."""
        if not 0 < len(points) <= self.max_locations_per_request:
            raise ValueError(f"Between 1 and {self.max_locations_per_request} points required.")
        form = {
            "latitude": ",".join(f"{point.lat:.4f}" for point in points),
            "longitude": ",".join(f"{point.lon:.4f}" for point in points),
            "hourly": ",".join(HOURLY_VARIABLES),
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "temperature_unit": "fahrenheit",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "start_date": first_day.isoformat(),
            "end_date": last_day.isoformat(),
        }
        if self._api_key:
            form["apikey"] = self._api_key
        # POST keeps long coordinate lists out of the URL (and out of access logs).
        response = self._http.post(self._url, provider=FORECAST_PROVIDER, form=form)
        body = json_body(response, provider=FORECAST_PROVIDER)
        if response.status_code != 200:
            reason = body.get("reason", "") if isinstance(body, dict) else ""
            raise UpstreamResponseError(
                f"Open-Meteo rejected the request (HTTP {response.status_code}): {reason}",
                provider=FORECAST_PROVIDER,
            )
        locations = body if isinstance(body, list) else [body]
        if len(locations) != len(points):
            raise UpstreamResponseError(
                f"Asked for {len(points)} locations, received {len(locations)}.",
                provider=FORECAST_PROVIDER,
            )
        expected_start = datetime.combine(first_day, datetime.min.time(), tzinfo=UTC)
        expected_hours = ((last_day - first_day).days + 1) * 24
        return [
            parse_hourly_location(location, expected_start, expected_hours)
            for location in locations
        ]


def parse_hourly_location(
    location: Mapping[str, Any], expected_start: datetime, expected_hours: int
) -> HourlyForecast:
    """Validate and convert one location's ``hourly`` block to a forecast series."""
    try:
        hourly = location["hourly"]
        units = location["hourly_units"]
        times = np.asarray(hourly["time"], dtype=np.int64)
        values = {name: _float_array(hourly[name]) for name in HOURLY_VARIABLES}
        wind = values["wind_speed_10m"] * _factor(_SPEED_TO_MPH, units["wind_speed_10m"])
        gust = values["wind_gusts_10m"] * _factor(_SPEED_TO_MPH, units["wind_gusts_10m"])
        rain = values["rain"] * _factor(_PRECIPITATION_TO_INCHES, units["rain"])
        showers = values["showers"] * _factor(_PRECIPITATION_TO_INCHES, units["showers"])
        snow = values["snowfall"] * _factor(_SNOWFALL_TO_INCHES, units["snowfall"])
        to_fahrenheit = _TEMPERATURE_TO_F[units["temperature_2m"]]
    except (KeyError, TypeError, ValueError) as exc:
        raise UpstreamResponseError(
            f"Unexpected Open-Meteo forecast format: {exc!r}", provider=FORECAST_PROVIDER
        ) from exc

    start_epoch = int(expected_start.timestamp())
    if (
        times.size != expected_hours
        or times[0] != start_epoch
        or np.any(np.diff(times) != 3600)
        or any(array.size != times.size for array in values.values())
    ):
        raise UpstreamResponseError(
            "Open-Meteo hourly series does not match the requested window.",
            provider=FORECAST_PROVIDER,
        )
    return HourlyForecast(
        start=expected_start,
        wind_mph=wind,
        gust_mph=gust,
        # Large-scale rain plus convective showers = liquid precipitation. Some
        # models omit showers; a missing showers value then counts as none.
        rain_in=np.where(np.isnan(showers), rain, rain + showers),
        snow_in=snow,
        temperature_f=to_fahrenheit(values["temperature_2m"]),
        weather_code=values["weather_code"],
    )


def _float_array(values: Sequence[float | None]) -> FloatArray:
    """JSON numbers with ``null`` → float array with NaN."""
    return np.array([np.nan if value is None else value for value in values], dtype=np.float64)


def _factor(table: Mapping[str, float], unit: str) -> float:
    try:
        return table[unit]
    except KeyError:
        raise ValueError(f"unsupported unit {unit!r}") from None


# ---------------------------------------------------------------------------
# Geocoding
# ---------------------------------------------------------------------------
US_STATES: Final[Mapping[str, str]] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina",
    "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont",
    "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin",
    "WY": "Wyoming",
}  # fmt: skip
CA_PROVINCES: Final[Mapping[str, str]] = {
    "AB": "Alberta", "BC": "British Columbia", "MB": "Manitoba", "NB": "New Brunswick",
    "NL": "Newfoundland and Labrador", "NS": "Nova Scotia", "NT": "Northwest Territories",
    "NU": "Nunavut", "ON": "Ontario", "PE": "Prince Edward Island", "QC": "Quebec",
    "SK": "Saskatchewan", "YT": "Yukon",
}  # fmt: skip
_REGION_CODES: Final = {**US_STATES, **CA_PROVINCES}
_REGION_ABBREVIATIONS: Final = {name.lower(): code for code, name in _REGION_CODES.items()}
_TRAILING_REGION = re.compile(r"^(?P<name>.+?)[\s,]+(?P<region>[A-Za-z]{2})$")


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    region: str | None
    country_code: str
    location: LatLon
    population: int | None

    @property
    def label(self) -> str:
        """Trucking-style label: ``"Denver, CO"`` (country appended outside the US)."""
        region = self.region or ""
        short_region = _REGION_ABBREVIATIONS.get(region.lower(), region)
        parts = [self.name, *([short_region] if short_region else [])]
        if self.country_code != "US":
            parts.append(self.country_code)
        return ", ".join(parts)


class OpenMeteoGeocodingProvider:
    """City/town search (GeoNames-backed), including US ZIP and Canadian postal codes."""

    def __init__(self, http: HttpClient, url: str) -> None:
        self._http = http
        self._url = url

    def search(self, query: str, *, limit: int, country_codes: Sequence[str]) -> list[Place]:
        name, region_hint = split_region_hint(query)
        params = {"name": name, "count": "20", "language": "en", "format": "json"}
        if len(country_codes) == 1:
            params["countryCode"] = country_codes[0]
        response = self._http.get(self._url, provider=GEOCODING_PROVIDER, params=params)
        body = json_body(response, provider=GEOCODING_PROVIDER)
        if response.status_code != 200 or not isinstance(body, dict):
            raise UpstreamResponseError(
                f"Geocoding failed (HTTP {response.status_code}).", provider=GEOCODING_PROVIDER
            )
        allowed = {code.upper() for code in country_codes}
        places = [
            place
            for result in body.get("results", [])  # the key is absent when nothing matches
            if (place := _parse_place(result, allowed)) is not None
        ]
        if region_hint:
            # Stable sort: matching places first, the provider's relevance order otherwise.
            places.sort(key=lambda place: not _matches_region(place, region_hint))
        return places[:limit]


def split_region_hint(query: str) -> tuple[str, str | None]:
    """``"Kansas City, MO"`` / ``"kansas city mo"`` → ``("Kansas City", "MO")``.

    A trailing US state or Canadian province (two-letter code, or full name
    after a comma) becomes a ranking hint; anything else is searched verbatim.
    """
    cleaned = " ".join(query.split())
    match = _TRAILING_REGION.match(cleaned)
    if match and match["region"].upper() in _REGION_CODES:
        return match["name"].rstrip(","), match["region"].upper()
    if "," in cleaned:  # "Chicago, Illinois" → ("Chicago", "IL")
        name, region = (part.strip() for part in cleaned.split(",", 1))
        return name, _REGION_ABBREVIATIONS.get(region.lower())
    return cleaned, None


def _parse_place(result: Mapping[str, Any], allowed_countries: set[str]) -> Place | None:
    """A populated place in an allowed country, or ``None``."""
    try:
        country = str(result["country_code"]).upper()
        if country not in allowed_countries or not str(result["feature_code"]).startswith("PPL"):
            return None
        return Place(
            name=str(result["name"]),
            region=result.get("admin1"),
            country_code=country,
            location=LatLon(float(result["latitude"]), float(result["longitude"])),
            population=result.get("population"),
        )
    except (KeyError, TypeError, ValueError):
        return None  # skip malformed entries rather than failing the whole search


def _matches_region(place: Place, region_code: str) -> bool:
    return (place.region or "").lower() == _REGION_CODES[region_code].lower()
