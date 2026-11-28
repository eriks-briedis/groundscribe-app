"""The session cookie.

It carries an opaque random token and nothing else. Scripts cannot read it
(``HttpOnly``), it is not sent on cross-site requests that change something
(``SameSite=Lax``), and it is ``Secure`` whenever the site is served over
HTTPS.
"""

from __future__ import annotations

from fastapi import Request, Response

from groundscribe.accounts.sessions import OpenedSession
from groundscribe.accounts.settings import AccountSettings
from groundscribe.api.http import wants_secure_cookies

SESSION_COOKIE = "groundscribe_session"


def start_session(
    request: Request, response: Response, opened: OpenedSession, settings: AccountSettings
) -> None:
    """Hand the browser the token of a session that was just opened."""
    response.set_cookie(
        SESSION_COOKIE,
        opened.token,
        # The browser keeps it for the absolute lifetime; the idle limit is the
        # server's to enforce.
        max_age=int(settings.session_max.total_seconds()),
        path="/",
        secure=wants_secure_cookies(request),
        httponly=True,
        samesite="lax",
    )


def end_session(request: Request, response: Response) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=wants_secure_cookies(request),
        httponly=True,
        samesite="lax",
    )


__all__ = ["SESSION_COOKIE", "end_session", "start_session"]
