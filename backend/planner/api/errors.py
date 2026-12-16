"""Consistent JSON error envelope for every API failure.

Shape: ``{"error": {"code": "<stable_code>", "message": "<human text>", "details": …}}``.
Codes are stable identifiers the frontend can switch on; messages are safe to
show to users. Unexpected exceptions are logged with their traceback and
reported generically, so internals never leak to clients.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any

from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from planner.providers.errors import (
    DistanceLimitExceededError,
    LocationNotRoutableError,
    ProviderError,
    RouteNotFoundError,
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)
from planner.services.trip_planner import InvalidTripError

logger = logging.getLogger(__name__)


class LocationNotFoundError(Exception):
    """A place query (origin or destination) matched nothing."""

    def __init__(self, field: str, query: str) -> None:
        super().__init__(f"No place matches {query!r}.")
        self.field = field
        self.query = query


@dataclass(frozen=True, slots=True)
class _Mapping:
    status: int
    code: str


_PROVIDER_ERRORS: dict[type[ProviderError], _Mapping] = {
    RouteNotFoundError: _Mapping(status.HTTP_422_UNPROCESSABLE_ENTITY, "route_not_found"),
    LocationNotRoutableError: _Mapping(
        status.HTTP_422_UNPROCESSABLE_ENTITY, "location_not_routable"
    ),
    DistanceLimitExceededError: _Mapping(status.HTTP_422_UNPROCESSABLE_ENTITY, "trip_too_long"),
    UpstreamRateLimitedError: _Mapping(
        status.HTTP_503_SERVICE_UNAVAILABLE, "upstream_rate_limited"
    ),
    UpstreamUnavailableError: _Mapping(status.HTTP_503_SERVICE_UNAVAILABLE, "upstream_unavailable"),
    UpstreamResponseError: _Mapping(status.HTTP_502_BAD_GATEWAY, "upstream_error"),
}


def error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> Response:
    body: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        body["details"] = details
    return Response({"error": body}, status=status_code, headers=headers)


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    if isinstance(exc, ProviderError):
        return _provider_error(exc)
    if isinstance(exc, InvalidTripError):
        return error_response(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid_trip", str(exc))
    if isinstance(exc, LocationNotFoundError):
        return error_response(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "location_not_found",
            str(exc),
            details={"field": exc.field},
        )

    # DRF's own handler knows each APIException's status and headers (e.g. the
    # Retry-After of a throttled request); only the body is replaced.
    response = drf_exception_handler(exc, context)
    if response is None:
        logger.exception("Unhandled error while serving %s", context.get("view"))
        return error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "internal_error",
            "Something went wrong on our side.",
        )
    code, message, details = _describe_api_exception(exc, response.data)
    envelope = error_response(response.status_code, code, message, details=details)
    response.data = envelope.data
    return response


def _describe_api_exception(exc: Exception, data: Any) -> tuple[str, str, Any]:
    """Stable code, user-facing message and optional details for a DRF exception."""
    if isinstance(exc, exceptions.ValidationError):
        return "invalid_request", "The request is invalid; see details.", exc.detail
    if isinstance(exc, exceptions.Throttled):
        return "rate_limited", "Too many requests. Please wait a moment and try again.", None
    code = exc.default_code if isinstance(exc, exceptions.APIException) else "error"
    detail = data.get("detail", "Request failed.") if isinstance(data, dict) else "Request failed."
    return str(code), str(detail), None


def _provider_error(exc: ProviderError) -> Response:
    mapping = next(
        (value for kind, value in _PROVIDER_ERRORS.items() if isinstance(exc, kind)),
        _Mapping(status.HTTP_502_BAD_GATEWAY, "upstream_error"),
    )
    headers = None
    if isinstance(exc, UpstreamRateLimitedError) and exc.retry_after_s is not None:
        headers = {"Retry-After": str(math.ceil(exc.retry_after_s))}
    logger.warning("Provider failure (%s): %s", exc.provider, exc.message)
    return error_response(
        mapping.status,
        mapping.code,
        exc.message,
        details={"provider": exc.provider},
        headers=headers,
    )
