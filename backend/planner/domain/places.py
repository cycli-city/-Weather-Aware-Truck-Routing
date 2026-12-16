"""Places: search results, trucking-style labels and free-text query parsing."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from planner.domain.geo import LatLon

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
REGION_NAMES: Final[Mapping[str, str]] = {**US_STATES, **CA_PROVINCES}
_REGION_CODES_BY_NAME: Final = {name.lower(): code for code, name in REGION_NAMES.items()}

_TRAILING_REGION = re.compile(r"^(?P<name>.+?)[\s,]+(?P<region>[A-Za-z]{2})$")
_COORDINATES = re.compile(
    r"^\s*(?P<lat>[-+]?\d{1,2}(?:\.\d+)?)\s*[,\s]\s*(?P<lon>[-+]?\d{1,3}(?:\.\d+)?)\s*$"
)


@dataclass(frozen=True, slots=True)
class Place:
    name: str
    region: str | None
    country_code: str | None
    location: LatLon
    population: int | None = None

    @property
    def label(self) -> str:
        """Trucking-style label: ``"Denver, CO"``; the country is added outside the US."""
        region = self.region or ""
        parts = [self.name]
        if region:
            parts.append(_REGION_CODES_BY_NAME.get(region.lower(), region))
        if self.country_code and self.country_code != "US":
            parts.append(self.country_code)
        return ", ".join(parts)


def split_region_hint(query: str) -> tuple[str, str | None]:
    """``"Kansas City, MO"`` / ``"kansas city mo"`` → ``("Kansas City", "MO")``.

    A trailing US state or Canadian province (two-letter code, or full name
    after a comma) becomes a ranking hint; anything else is searched verbatim.
    """
    cleaned = " ".join(query.split())
    match = _TRAILING_REGION.match(cleaned)
    if match and match["region"].upper() in REGION_NAMES:
        return match["name"].rstrip(","), match["region"].upper()
    if "," in cleaned:  # "Chicago, Illinois" → ("Chicago", "IL")
        name, region = (part.strip() for part in cleaned.split(",", 1))
        return name, _REGION_CODES_BY_NAME.get(region.lower())
    return cleaned, None


def matches_region(place: Place, region_code: str) -> bool:
    return (place.region or "").lower() == REGION_NAMES[region_code].lower()


def parse_coordinates(query: str) -> LatLon | None:
    """``"41.8781, -87.6298"`` → a coordinate, for exact pick-up/drop-off points."""
    match = _COORDINATES.match(query)
    if not match:
        return None
    try:
        return LatLon(float(match["lat"]), float(match["lon"]))
    except ValueError:  # out of range
        return None
