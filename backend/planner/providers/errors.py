"""Provider failure taxonomy, independent of any vendor's error format."""

from __future__ import annotations


class ProviderError(Exception):
    """An upstream service failed or returned something unusable."""

    def __init__(self, message: str, *, provider: str) -> None:
        super().__init__(message)
        self.message = message
        self.provider = provider


class UpstreamUnavailableError(ProviderError):
    """Network failure, timeout or server error that persisted through retries."""


class UpstreamRateLimitedError(ProviderError):
    """The service refused the request because a usage quota was exhausted."""

    def __init__(self, message: str, *, provider: str, retry_after_s: float | None) -> None:
        super().__init__(message, provider=provider)
        self.retry_after_s = retry_after_s


class UpstreamResponseError(ProviderError):
    """The response was malformed or violated the documented contract."""


class RouteNotFoundError(ProviderError):
    """No drivable path connects the requested locations."""


class LocationNotRoutableError(ProviderError):
    """A requested location is too far from any road the vehicle may use."""


class DistanceLimitExceededError(ProviderError):
    """The trip is longer than the routing service accepts."""
