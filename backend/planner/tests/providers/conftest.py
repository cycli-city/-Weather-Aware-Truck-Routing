"""Helpers for provider tests: an HttpClient wired to an in-memory transport."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from planner.providers.http import HttpClient

Handler = Callable[[httpx.Request], httpx.Response]


def make_client(
    handler: Handler,
    *,
    max_retries: int = 1,
    sleep: Callable[[float], None] = lambda _seconds: None,
) -> HttpClient:
    return HttpClient(
        user_agent="test-agent/1.0",
        timeout_s=5.0,
        max_retries=max_retries,
        transport=httpx.MockTransport(handler),
        sleep=sleep,
    )


@pytest.fixture
def client_factory() -> Callable[..., HttpClient]:
    return make_client
