"""Place search with caching; typed coordinates are answered without any API call."""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from typing import Final, Protocol

from planner.domain.places import Place, parse_coordinates
from planner.services.cache import Cache

MIN_QUERY_LENGTH: Final = 2


class GeocodingProvider(Protocol):
    def search(self, query: str, *, limit: int, country_codes: Sequence[str]) -> list[Place]: ...


class GeocodingService:
    def __init__(
        self,
        provider: GeocodingProvider,
        cache: Cache,
        *,
        ttl_s: int,
        country_codes: Sequence[str],
    ) -> None:
        self._provider = provider
        self._cache = cache
        self._ttl_s = ttl_s
        self._country_codes = tuple(country_codes)

    def search(self, query: str, *, limit: int) -> list[Place]:
        normalized = " ".join(query.split())
        if len(normalized) < MIN_QUERY_LENGTH:
            return []
        if (point := parse_coordinates(normalized)) is not None:
            label = f"{point.lat:.5f}, {point.lon:.5f}"
            return [Place(name=label, region=None, country_code=None, location=point)]

        digest = hashlib.sha256(normalized.lower().encode()).hexdigest()[:32]
        key = f"geo:v1:{digest}:{limit}:{','.join(self._country_codes)}"
        cached: list[Place] | None = self._cache.get(key)
        if cached is not None:
            return cached
        places = self._provider.search(normalized, limit=limit, country_codes=self._country_codes)
        self._cache.set(key, places, self._ttl_s)
        return places
