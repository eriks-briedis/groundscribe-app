"""What a request says about where it came from, and how far to believe it.

Behind a reverse proxy the scheme, host and client address the application sees
are the proxy's. The ``X-Forwarded-*`` headers carry the real ones, and anybody
can send those headers, so they are read only when the operator has said a
proxy is in front (``GROUNDSCRIBE_TRUST_PROXY``). The right-most value is
used: it is the one the nearest proxy wrote.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

from fastapi import Request

TRUST_PROXY_ENV = "GROUNDSCRIBE_TRUST_PROXY"
SECURE_COOKIES_ENV = "GROUNDSCRIBE_SECURE_COOKIES"

UNKNOWN_CLIENT = "unknown"


@dataclass(frozen=True)
class HttpSettings:
    """How the application is exposed. Both flags are off unless set to any value."""

    trust_proxy: bool = False
    #: Mark cookies ``Secure`` even when the request does not look like HTTPS.
    secure_cookies: bool = False

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> HttpSettings:
        source = os.environ if environ is None else environ
        return cls(
            trust_proxy=bool(source.get(TRUST_PROXY_ENV, "").strip()),
            secure_cookies=bool(source.get(SECURE_COOKIES_ENV, "").strip()),
        )


def http_settings(request: Request) -> HttpSettings:
    settings: HttpSettings = request.app.state.http_settings
    return settings


def route_path(request: Request) -> str:
    """The request's path as the application's own routes see it.

    Served under a prefix (``/api`` when one process also serves the web app),
    the URL carries the prefix and the routes do not. Anything that compares a
    path with a route must use this, or a public path stops being public the
    moment the application is mounted.
    """
    path: str = request.scope["path"]
    prefix: str = request.scope.get("root_path", "")
    if prefix and path.startswith(f"{prefix}/"):
        return path[len(prefix) :]
    return path


def _forwarded(request: Request, header: str) -> str | None:
    if not http_settings(request).trust_proxy:
        return None
    value = request.headers.get(header, "").rpartition(",")[2].strip()
    return value or None


def request_host(request: Request) -> str:
    """The host, with its port if any, the browser addressed."""
    return _forwarded(request, "x-forwarded-host") or request.headers.get("host", "")


def request_scheme(request: Request) -> str:
    """The scheme the browser used: ``http`` or ``https``."""
    return (_forwarded(request, "x-forwarded-proto") or request.url.scheme).lower()


def is_https(request: Request) -> bool:
    return request_scheme(request) == "https"


def wants_secure_cookies(request: Request) -> bool:
    return http_settings(request).secure_cookies or is_https(request)


def client_address(request: Request) -> str:
    """The address sign-in throttling counts against."""
    forwarded = _forwarded(request, "x-forwarded-for")
    if forwarded is not None:
        return forwarded
    return request.client.host if request.client is not None else UNKNOWN_CLIENT


__all__ = [
    "SECURE_COOKIES_ENV",
    "TRUST_PROXY_ENV",
    "UNKNOWN_CLIENT",
    "HttpSettings",
    "client_address",
    "http_settings",
    "is_https",
    "request_host",
    "request_scheme",
    "route_path",
    "wants_secure_cookies",
]
