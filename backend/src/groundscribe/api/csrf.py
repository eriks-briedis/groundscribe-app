"""Protection against cross-site request forgery.

Two independent checks on every request that can change something (any method
other than GET, HEAD and OPTIONS), signed in or not:

- **Double submit.** The browser holds a random value in a cookie that scripts
  on this site can read. A request must repeat it in the ``X-CSRF-Token``
  header. Another site can make the browser send the cookie, but cannot read
  it, so it cannot produce the header.
- **Origin.** When the browser states where the request came from, that must be
  where the request was sent: the same scheme, host and port. The scheme
  counts because a page served over plain HTTP on the same host can be written
  by anyone on the network path.

The session cookie is also ``SameSite=Lax``, which already keeps it off
cross-site POSTs in current browsers. These checks do not depend on that.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlsplit

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from groundscribe.accounts.tokens import new_token
from groundscribe.api.http import request_host, request_scheme, wants_secure_cookies

CSRF_COOKIE = "groundscribe_csrf"
CSRF_HEADER = "X-CSRF-Token"

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

#: The value protects nothing by being short-lived, so the cookie is long-lived:
#: a tab left open for weeks can still submit a form.
CSRF_COOKIE_MAX_AGE = 365 * 24 * 60 * 60

MISSING_TOKEN = "The request has no CSRF token. Reload the page and try again."
WRONG_TOKEN = "The CSRF token does not match. Reload the page and try again."
WRONG_ORIGIN = "The request came from another origin and was refused."


def csrf_refusal(request: Request) -> Response | None:
    """The 403 that refuses a forged request, or ``None`` for one that may proceed."""
    if request.method in SAFE_METHODS:
        return None
    origin = request.headers.get("origin")
    if origin is not None and not _is_own_origin(request, origin):
        return _refuse(WRONG_ORIGIN)
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get(CSRF_HEADER)
    if not cookie or not header:
        return _refuse(MISSING_TOKEN)
    if not secrets.compare_digest(cookie.encode("utf-8"), header.encode("utf-8")):
        return _refuse(WRONG_TOKEN)
    return None


def ensure_csrf_cookie(request: Request, response: Response) -> None:
    """Give a browser that has no CSRF cookie one, on whatever it asked for."""
    if request.cookies.get(CSRF_COOKIE):
        return
    response.set_cookie(
        CSRF_COOKIE,
        new_token(),
        max_age=CSRF_COOKIE_MAX_AGE,
        path="/",
        secure=wants_secure_cookies(request),
        # Readable by the web app's scripts: repeating it in a header is the check.
        httponly=False,
        samesite="lax",
    )


def _is_own_origin(request: Request, origin: str) -> bool:
    """Whether ``origin`` is the scheme, host and port this request was sent to."""
    stated = urlsplit(origin)
    # An installation told that it is reached over HTTPS only (secure cookies)
    # is, whatever scheme its proxy speaks to it.
    scheme = "https" if wants_secure_cookies(request) else request_scheme(request)
    return (stated.scheme.lower(), stated.netloc.lower()) == (
        scheme,
        request_host(request).lower(),
    )


def _refuse(detail: str) -> Response:
    return JSONResponse(status_code=403, content={"detail": detail})


__all__ = [
    "CSRF_COOKIE",
    "CSRF_COOKIE_MAX_AGE",
    "CSRF_HEADER",
    "MISSING_TOKEN",
    "SAFE_METHODS",
    "WRONG_ORIGIN",
    "WRONG_TOKEN",
    "csrf_refusal",
    "ensure_csrf_cookie",
]
