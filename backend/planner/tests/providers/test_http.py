"""HttpClient: retry policy, rate limiting and error mapping."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from planner.providers.errors import (
    UpstreamRateLimitedError,
    UpstreamResponseError,
    UpstreamUnavailableError,
)
from planner.providers.http import _delay_from_reason, json_body
from planner.tests.providers.conftest import make_client

URL = "https://api.example.test/v1/thing"


def test_sends_identifying_user_agent() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    response = make_client(handler).get(URL, provider="test")

    assert response.json() == {"ok": True}
    assert seen[0].headers["User-Agent"] == "test-agent/1.0"


def test_retries_transient_server_errors_then_succeeds() -> None:
    statuses = iter([503, 200])

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(next(statuses), json={})

    assert make_client(handler).get(URL, provider="test").status_code == 200


def test_gives_up_after_the_retry_budget() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(502)

    with pytest.raises(UpstreamUnavailableError, match="HTTP 502"):
        make_client(handler, max_retries=2).get(URL, provider="test")
    assert calls == 3


def test_transport_failures_are_retried_and_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    with pytest.raises(UpstreamUnavailableError, match="ConnectTimeout"):
        make_client(handler).get(URL, provider="test")


def test_rate_limit_is_retried_once_after_a_pause() -> None:
    statuses = iter([429, 200])
    pauses: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(next(statuses), json={})

    client = make_client(handler, sleep=pauses.append)
    assert client.get(URL, provider="test").status_code == 200
    assert len(pauses) == 1


def test_persistent_rate_limit_is_raised_with_retry_after() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "42"})

    with pytest.raises(UpstreamRateLimitedError) as caught:
        make_client(handler).get(URL, provider="test")
    assert caught.value.retry_after_s == 42.0
    assert calls == 2


def test_rate_limit_delay_comes_from_the_upstream_reason_when_headers_are_absent() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={"reason": "Minutely API request limit exceeded. Please try again in one minute."},
        )

    with pytest.raises(UpstreamRateLimitedError) as caught:
        make_client(handler).get(URL, provider="test")
    assert caught.value.retry_after_s == 60.0


@pytest.mark.parametrize(
    ("reason", "expected_s"),
    [
        ("Minutely API request limit exceeded.", 60.0),
        ("Hourly API request limit exceeded.", 1800.0),  # at 12:30:00
        ("Daily API request limit exceeded. Please try again tomorrow.", 11.5 * 3600),
        ("Too many requests", None),
        ("", None),
    ],
)
def test_delay_from_reason(reason: str, expected_s: float | None) -> None:
    assert _delay_from_reason(reason, now=datetime(2026, 12, 17, 12, 30, tzinfo=UTC)) == expected_s


def test_non_retryable_server_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    with pytest.raises(UpstreamUnavailableError, match="HTTP 500"):
        make_client(handler).get(URL, provider="test")


def test_client_errors_are_returned_for_the_adapter_to_interpret() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad input"})

    assert make_client(handler).post(URL, provider="test", json={}).status_code == 400


def test_non_json_body_is_a_contract_violation() -> None:
    response = httpx.Response(200, text="<html>maintenance</html>")
    with pytest.raises(UpstreamResponseError, match="non-JSON"):
        json_body(response, provider="test")
