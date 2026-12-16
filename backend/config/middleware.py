"""Site-wide HTTP response hardening."""

from __future__ import annotations

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponseBase


class SecurityHeadersMiddleware:
    """Adds ``Content-Security-Policy`` and ``Permissions-Policy`` to every response.

    It sits before WhiteNoise, so the single-page app's ``index.html`` and
    assets get the headers too. Paths starting with one of
    ``CONTENT_SECURITY_POLICY_EXEMPT_PREFIXES`` (the interactive API docs, which
    load Swagger UI from a CDN) are served without a content security policy.
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self._get_response = get_response
        self._policy: str = settings.CONTENT_SECURITY_POLICY
        self._exempt = tuple(settings.CONTENT_SECURITY_POLICY_EXEMPT_PREFIXES)
        self._permissions: str = settings.PERMISSIONS_POLICY

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        response = self._get_response(request)
        if not request.path.startswith(self._exempt):
            response.headers.setdefault("Content-Security-Policy", self._policy)
        response.headers.setdefault("Permissions-Policy", self._permissions)
        return response
