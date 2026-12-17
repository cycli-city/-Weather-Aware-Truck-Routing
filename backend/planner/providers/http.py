"""Shared HTTP client for upstream APIs: pooling, timeouts, retries, timing logs.

Retry policy, per request:

* Transport failures and 502/503/504 are retried with jittered exponential
  backoff (``max_retries`` times), because they are usually transient.
* A 429 is retried exactly once, after a short pause. Free public tiers are
  served by several nodes whose quota counters disagree for a shared egress IP
  (observed with Open-Meteo: one of three simultaneous requests refused as
  "daily limit exceeded" while the others succeeded), so one polite second
  attempt usually succeeds. Persistent limiting then surfaces to the caller as
  ``UpstreamRateLimitedError``, which degrades gracefully.

Every request issued through this client is idempotent (routing, forecast and
geocoding queries), which is what makes retries safe.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from planner.providers.errors import (
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = frozenset({502, 503, 504})
_CONNECT_TIMEOUT_S = 5.0


class HttpClient:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout_s: float,
        max_retries: int = 1,
        backoff_s: float = 0.4,
        rate_limit_pause_s: float = 1.0,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._client = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=httpx.Timeout(timeout_s, connect=min(_CONNECT_TIMEOUT_S, timeout_s)),
            transport=transport,
            follow_redirects=False,
        )
        self._max_retries = max_retries
        self._backoff_s = backoff_s
        self._rate_limit_pause_s = rate_limit_pause_s
        self._sleep = sleep

    def close(self) -> None:
        self._client.close()

    def get(
        self, url: str, *, provider: str, params: Mapping[str, str] | None = None
    ) -> httpx.Response:
        return self._request("GET", url, provider=provider, params=params)

    def post(
        self,
        url: str,
        *,
        provider: str,
        json: Any = None,
        form: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        return self._request("POST", url, provider=provider, json=json, data=form)

    def _request(self, method: str, url: str, *, provider: str, **kwargs: Any) -> httpx.Response:
        transient_failures = 0
        rate_limited = False
        attempt = 0
        while True:
            outcome = self._attempt(method, url, provider=provider, attempt=attempt, **kwargs)
            attempt += 1
            if isinstance(outcome, str):  # transient failure
                transient_failures += 1
                if transient_failures > self._max_retries:
                    raise UpstreamUnavailableError(
                        f"{provider} is unavailable ({outcome}).", provider=provider
                    )
                self._pause(self._backoff_s * 2 ** (transient_failures - 1))
            elif outcome.status_code == 429 and not rate_limited:
                rate_limited = True
                logger.warning(
                    "%s answered 429: %s",
                    provider,
                    _rate_limit_reason(outcome) or "no reason given",
                )
                self._pause(self._rate_limit_pause_s)
            elif outcome.status_code == 429:
                raise UpstreamRateLimitedError(
                    f"{provider} is rate limiting requests.",
                    provider=provider,
                    retry_after_s=_retry_after_s(outcome),
                )
            else:
                return outcome

    def _pause(self, seconds: float) -> None:
        # Jitter de-synchronizes concurrent retries; not security-relevant.
        self._sleep(seconds * random.uniform(0.5, 1.5))  # noqa: S311

    def _attempt(
        self, method: str, url: str, *, provider: str, attempt: int, **kwargs: Any
    ) -> httpx.Response | str:
        """Send once: a response, or a description of a transient (retryable) failure."""
        started = time.perf_counter()
        try:
            response = self._client.request(method, url, **kwargs)
        except httpx.TransportError as exc:  # connection failures and timeouts
            self._log(
                provider, method, url, outcome=type(exc).__name__, started=started, attempt=attempt
            )
            return type(exc).__name__
        self._log(
            provider, method, url, outcome=response.status_code, started=started, attempt=attempt
        )
        if response.status_code in _RETRYABLE_STATUS:
            return f"HTTP {response.status_code}"
        if response.status_code >= 500:
            raise UpstreamUnavailableError(
                f"{provider} failed with HTTP {response.status_code}.", provider=provider
            )
        return response

    @staticmethod
    def _log(
        provider: str, method: str, url: str, *, outcome: object, started: float, attempt: int
    ) -> None:
        logger.info(
            "upstream %s %s %s -> %s in %.0f ms (attempt %d)",
            provider,
            method,
            httpx.URL(url).path,
            outcome,
            (time.perf_counter() - started) * 1000.0,
            attempt + 1,
        )


def json_body(response: httpx.Response, *, provider: str) -> Any:
    """Decode a JSON body, treating anything undecodable as a contract violation."""
    try:
        return response.json()
    except ValueError as exc:
        raise UpstreamResponseError(
            f"{provider} returned a non-JSON response (HTTP {response.status_code}).",
            provider=provider,
        ) from exc


def _retry_after_s(response: httpx.Response) -> float | None:
    """Seconds until the quota resets, from the headers or else the upstream's reason text."""
    retry_after = response.headers.get("Retry-After")
    if retry_after and retry_after.strip().isdigit():
        return float(retry_after)
    reset_epoch = response.headers.get("X-RateLimit-Reset")
    if reset_epoch:
        try:
            return max(0.0, float(reset_epoch) - time.time())
        except ValueError:
            pass
    return _delay_from_reason(_rate_limit_reason(response))


def _rate_limit_reason(response: httpx.Response) -> str:
    """The upstream's own explanation of a 429 (Open-Meteo: ``{"reason": "..."}``)."""
    try:
        body = response.json()
    except ValueError:
        return ""
    reason = body.get("reason") if isinstance(body, dict) else None
    return reason if isinstance(reason, str) else ""


def _delay_from_reason(reason: str, *, now: datetime | None = None) -> float | None:
    """Seconds until a quota named in a reason resets ("Minutely/Hourly/Daily ... limit")."""
    lowered = reason.lower()
    now = now or datetime.now(UTC)
    if "minutely" in lowered:
        return 60.0
    if "hourly" in lowered:
        return float(3600 - (now.minute * 60 + now.second))
    if "daily" in lowered:  # counters reset at midnight UTC
        midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return (midnight - now).total_seconds()
    return None
