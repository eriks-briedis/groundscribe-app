"""Sessions: the cookie, when a session ends, and a user's control over their own."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.engine import Engine

from account_helpers import (
    ADMIN_PASSWORD,
    FIREFOX_ON_LINUX,
    START,
    Browser,
    SteppedClock,
    enrol,
    make_runtime,
    set_cookies,
)
from groundscribe.accounts.models import UserSession
from groundscribe.accounts.sessions import TOUCH_INTERVAL
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.tokens import hash_token
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.deps import UNAUTHENTICATED
from groundscribe.api.http import HttpSettings
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime

SETTINGS = AccountSettings()
IDLE_DAYS = SETTINGS.session_idle.days
MAX_DAYS = SETTINGS.session_max.days


def _sessions(runtime: Runtime) -> list[UserSession]:
    with runtime.read_transaction() as session:
        return list(session.scalars(select(UserSession).order_by(UserSession.created_at)))


def _signed_in(browser: Browser) -> bool:
    return browser.get("/auth/sessions").status_code == 200


# ---------------------------------------------------------------- the cookie


def test_the_session_cookie_is_http_only_lax_and_site_wide(admin: Browser) -> None:
    cookie = set_cookies(admin.sign_in("admin", ADMIN_PASSWORD))[SESSION_COOKIE]

    assert "httponly" in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert f"max-age={MAX_DAYS * 24 * 60 * 60}" in cookie
    assert "secure" not in cookie


def test_the_cookie_holds_an_opaque_token_stored_only_as_its_hash(
    admin: Browser, runtime: Runtime
) -> None:
    token = admin.http.cookies[SESSION_COOKIE]
    (row,) = _sessions(runtime)

    assert len(token) >= 43
    assert row.token_hash == hash_token(token)
    assert token not in repr(vars(row))


def test_cookies_are_secure_when_the_request_is_https(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    over_https = new_browser(base_url="https://testserver")

    status = over_https.http.get("/auth/status")
    signed_in = over_https.sign_in("admin", ADMIN_PASSWORD)

    assert "secure" in set_cookies(status)["groundscribe_csrf"]
    assert "secure" in set_cookies(signed_in)[SESSION_COOKIE]
    assert over_https.user() is not None


def test_a_forwarded_scheme_makes_cookies_secure_only_behind_a_trusted_proxy(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    behind_proxy = Browser(
        create_app(
            runtime_factory=lambda: runtime,
            access_check=require_session,
            http_settings=HttpSettings(trust_proxy=True),
        )
    )
    body = {"login": "admin", "password": ADMIN_PASSWORD}
    forwarded = {"X-Forwarded-Proto": "https"}

    untrusted = browser.post("/auth/sign-in", json=body, headers=forwarded)
    trusted = behind_proxy.post("/auth/sign-in", json=body, headers=forwarded)

    assert "secure" not in set_cookies(untrusted)[SESSION_COOKIE]
    assert "secure" in set_cookies(trusted)[SESSION_COOKIE]


def test_cookies_can_be_forced_secure(admin: Browser, runtime: Runtime) -> None:
    forced = Browser(
        create_app(
            runtime_factory=lambda: runtime,
            access_check=require_session,
            http_settings=HttpSettings(secure_cookies=True),
        )
    )

    response = forced.http.get("/auth/status")

    assert "secure" in set_cookies(response)["groundscribe_csrf"]


# ---------------------------------------------------------------- expiry


def test_a_session_ends_after_the_idle_limit_without_use(
    admin: Browser, clock: SteppedClock
) -> None:
    clock.advance(days=IDLE_DAYS, seconds=-1)
    assert _signed_in(admin)

    clock.advance(days=IDLE_DAYS)
    response = admin.get("/auth/sessions")

    assert response.status_code == 401
    assert response.json() == {"detail": UNAUTHENTICATED}
    assert admin.user() is None


def test_using_a_session_keeps_it_alive_past_the_idle_limit(
    admin: Browser, clock: SteppedClock
) -> None:
    for _ in range(4):
        clock.advance(days=IDLE_DAYS - 1)
        assert _signed_in(admin)


def test_a_session_ends_at_its_absolute_limit_however_much_it_is_used(
    admin: Browser, clock: SteppedClock
) -> None:
    for _ in range(MAX_DAYS // 10 - 1):
        clock.advance(days=10)
        assert _signed_in(admin)

    clock.advance(days=10, seconds=-1)
    assert _signed_in(admin)
    clock.advance(seconds=1)

    assert not _signed_in(admin)


def test_the_lifetimes_come_from_the_runtime_settings(
    tmp_path: Path, clock: SteppedClock, runtime: Runtime
) -> None:
    short = make_runtime(
        runtime.engine,
        tmp_path,
        clock=clock,
        account_settings=AccountSettings.from_env({"GROUNDSCRIBE_SESSION_IDLE_DAYS": "1"}),
    )
    browser = Browser(create_app(runtime_factory=lambda: short, access_check=require_session))
    browser.setup_admin()

    clock.advance(days=1)

    assert not _signed_in(browser)


def test_last_seen_is_written_at_most_once_a_minute(
    admin: Browser, clock: SteppedClock, runtime: Runtime
) -> None:
    opened_at = clock.now

    clock.advance(seconds=TOUCH_INTERVAL.total_seconds() - 1)
    admin.get("/auth/sessions")
    assert _sessions(runtime)[0].last_seen_at == opened_at

    clock.advance(seconds=1)
    admin.get("/auth/sessions")
    assert _sessions(runtime)[0].last_seen_at == clock.now


# ---------------------------------------------------------------- ending sessions


def test_signing_out_revokes_the_session_on_the_server(admin: Browser, runtime: Runtime) -> None:
    token = admin.http.cookies[SESSION_COOKIE]

    response = admin.post("/auth/sign-out")

    assert response.status_code == 204
    assert 'groundscribe_session=""' in set_cookies(response)[SESSION_COOKIE]
    assert _sessions(runtime)[0].revoked_at is not None
    admin.http.cookies.set(SESSION_COOKIE, token)
    assert admin.get("/auth/sessions").status_code == 401


def test_signing_out_needs_a_session(browser: Browser) -> None:
    assert browser.post("/auth/sign-out").status_code == 401


def test_a_user_sees_their_own_live_sessions_with_the_current_one_marked(
    admin: Browser, new_browser: Callable[..., Browser], clock: SteppedClock
) -> None:
    clock.advance(minutes=5)
    second = new_browser(user_agent=FIREFOX_ON_LINUX)
    second.sign_in("admin", ADMIN_PASSWORD)
    third = new_browser(user_agent="curl/8.5.0")
    third.sign_in("admin", ADMIN_PASSWORD)
    third.post("/auth/sign-out")

    listed = second.get("/auth/sessions").json()

    assert [(entry["label"], entry["current"]) for entry in listed] == [
        ("Firefox on Linux", True),
        ("Chrome on macOS", False),
    ]
    assert set(listed[0]) == {
        "id",
        "label",
        "created_at",
        "last_seen_at",
        "expires_at",
        "current",
    }
    assert listed[1]["expires_at"] == (START + timedelta(days=90)).isoformat().replace(
        "+00:00", "Z"
    )


def test_status_states_the_lifetimes_the_installation_runs_with(
    file_engine: Engine, tmp_path: Path
) -> None:
    settings = AccountSettings(
        session_idle=timedelta(days=3), setup_token_lifetime=timedelta(hours=5)
    )
    runtime = make_runtime(file_engine, tmp_path, account_settings=settings)
    visitor = Browser(create_app(runtime_factory=lambda: runtime, access_check=require_session))

    status = visitor.get("/auth/status").json()

    assert (status["session_idle_days"], status["setup_link_hours"]) == (3, 5)


def test_a_user_can_end_one_of_their_other_sessions(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    second = new_browser()
    second.sign_in("admin", ADMIN_PASSWORD)
    (other,) = [entry for entry in admin.get("/auth/sessions").json() if not entry["current"]]

    response = admin.delete(f"/auth/sessions/{other['id']}")

    assert response.status_code == 204
    assert not _signed_in(second)
    assert _signed_in(admin)


def test_ending_a_session_that_is_not_yours_or_not_there_is_404(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    writer = new_browser()
    enrol(admin, writer)
    (theirs,) = writer.get("/auth/sessions").json()

    someone_elses = admin.delete(f"/auth/sessions/{theirs['id']}")
    missing = admin.delete("/auth/sessions/no-such-session")

    assert (someone_elses.status_code, missing.status_code) == (404, 404)
    assert someone_elses.json() == missing.json() == {"detail": "No such session."}
    assert _signed_in(writer)


def test_revoking_the_others_keeps_only_the_current_session(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    others = [new_browser(), new_browser()]
    for other in others:
        other.sign_in("admin", ADMIN_PASSWORD)

    response = admin.post("/auth/sessions/revoke-others")

    assert response.json() == {"revoked": 2}
    assert _signed_in(admin)
    assert not any(_signed_in(other) for other in others)
    assert admin.post("/auth/sessions/revoke-others").json() == {"revoked": 0}
