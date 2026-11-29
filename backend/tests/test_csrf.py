"""Forgery protection: the double-submitted token and the origin check."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from account_helpers import ADMIN_PASSWORD, Browser, set_cookies
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.csrf import (
    CSRF_COOKIE,
    CSRF_HEADER,
    MISSING_TOKEN,
    WRONG_ORIGIN,
    WRONG_TOKEN,
)
from groundscribe.api.http import HttpSettings
from groundscribe.app.runtime import Runtime

ADMIN = {"display_name": "Admin", "login": "admin", "password": ADMIN_PASSWORD}


def test_status_issues_a_readable_lax_csrf_cookie(browser: Browser) -> None:
    cookie = set_cookies(browser.http.get("/auth/status"))[CSRF_COOKIE]

    assert "httponly" not in cookie
    assert "samesite=lax" in cookie
    assert "path=/" in cookie
    assert "secure" not in cookie
    assert len(browser.http.cookies[CSRF_COOKIE]) >= 43


def test_the_csrf_cookie_is_issued_on_any_response_when_missing_and_then_kept(
    browser: Browser,
) -> None:
    first = browser.http.get("/health")
    second = browser.http.get("/health")

    assert CSRF_COOKIE in set_cookies(first)
    assert CSRF_COOKIE not in set_cookies(second)


def test_each_browser_gets_its_own_csrf_token(new_browser: Callable[..., Browser]) -> None:
    assert new_browser().csrf_token() != new_browser().csrf_token()


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/setup/admin", ADMIN),
        ("/auth/sign-in", {"login": "admin", "password": ADMIN_PASSWORD}),
        ("/setup/tokens/anything", {"password": ADMIN_PASSWORD}),
    ],
)
def test_public_writes_need_the_token_too(
    browser: Browser, path: str, body: dict[str, str]
) -> None:
    browser.csrf_token()

    response = browser.http.post(path, json=body)

    assert response.status_code == 403
    assert response.json() == {"detail": MISSING_TOKEN}


def test_a_write_without_the_header_is_refused_and_changes_nothing(admin: Browser) -> None:
    response = admin.http.post("/auth/sign-out")

    assert (response.status_code, response.json()) == (403, {"detail": MISSING_TOKEN})
    assert admin.user() is not None


def test_a_write_with_the_header_but_no_cookie_is_refused(admin: Browser) -> None:
    token = admin.csrf_token()
    admin.http.cookies.delete(CSRF_COOKIE)

    response = admin.http.post("/auth/sign-out", headers={CSRF_HEADER: token})

    assert (response.status_code, response.json()) == (403, {"detail": MISSING_TOKEN})


def test_a_write_whose_header_differs_from_the_cookie_is_refused(admin: Browser) -> None:
    response = admin.post("/auth/sign-out", headers={CSRF_HEADER: "guessed"})

    assert (response.status_code, response.json()) == (403, {"detail": WRONG_TOKEN})
    assert admin.user() is not None


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_every_method_that_can_change_something_is_checked(admin: Browser, method: str) -> None:
    assert admin.http.request(method, "/auth/sessions").status_code == 403


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_reading_needs_no_token(admin: Browser, method: str) -> None:
    assert admin.http.request(method, "/auth/sessions").status_code != 403


@pytest.mark.parametrize("origin", ["http://elsewhere.example", "http://testserver:8443", "null"])
def test_a_write_from_another_origin_is_refused_even_with_the_token(
    admin: Browser, origin: str
) -> None:
    response = admin.post("/auth/sign-out", headers={"Origin": origin})

    assert (response.status_code, response.json()) == (403, {"detail": WRONG_ORIGIN})
    assert admin.user() is not None


def test_a_write_from_the_applications_own_origin_is_accepted(admin: Browser) -> None:
    assert admin.post("/auth/sign-out", headers={"Origin": "http://TestServer"}).status_code == 204


@pytest.mark.parametrize(
    "address",
    [
        "192.168.1.20:8000",
        "writer-desk.local:8000",
        "100.64.0.7:8000",
        "writer-desk.example-tailnet.ts.net:8000",
        "[fd7a:115c:a1e0::7]:8000",
    ],
)
def test_a_write_is_accepted_under_whatever_address_the_browser_used(
    admin: Browser, address: str
) -> None:
    """A local-network or tailnet address needs no configuration to work."""
    response = admin.post(
        "/auth/sign-out", headers={"Host": address, "Origin": f"http://{address}"}
    )

    assert response.status_code == 204


def test_a_forwarded_host_is_the_origin_only_behind_a_trusted_proxy(
    admin: Browser, runtime: Runtime
) -> None:
    behind_proxy = Browser(
        create_app(
            runtime_factory=lambda: runtime,
            access_check=require_session,
            http_settings=HttpSettings(trust_proxy=True),
        )
    )
    behind_proxy.sign_in("admin", ADMIN_PASSWORD)
    forwarded = {
        "Origin": "https://write.example.com",
        "X-Forwarded-Host": "write.example.com",
        "X-Forwarded-Proto": "https",
    }

    assert admin.post("/auth/sign-out", headers=forwarded).status_code == 403
    assert behind_proxy.post("/auth/sign-out", headers=forwarded).status_code == 204


def test_a_signed_out_client_is_told_401_before_anything_about_csrf(browser: Browser) -> None:
    assert browser.http.post("/auth/sign-out").status_code == 401


@pytest.mark.parametrize("origin", ["https://testserver", "ftp://testserver"])
def test_a_write_from_the_same_host_over_another_scheme_is_refused(
    admin: Browser, origin: str
) -> None:
    response = admin.post("/auth/sign-out", headers={"Origin": origin})

    assert (response.status_code, response.json()) == (403, {"detail": WRONG_ORIGIN})


def test_a_forwarded_scheme_is_the_origins_scheme_only_behind_a_trusted_proxy(
    admin: Browser, runtime: Runtime
) -> None:
    behind_proxy = Browser(
        create_app(
            runtime_factory=lambda: runtime,
            access_check=require_session,
            http_settings=HttpSettings(trust_proxy=True),
        )
    )
    behind_proxy.sign_in("admin", ADMIN_PASSWORD)
    https = {"Origin": "https://testserver", "X-Forwarded-Proto": "https"}
    downgraded = {"Origin": "http://testserver", "X-Forwarded-Proto": "https"}

    assert admin.post("/auth/sign-out", headers=https).status_code == 403
    assert behind_proxy.post("/auth/sign-out", headers=downgraded).status_code == 403
    assert behind_proxy.post("/auth/sign-out", headers=https).status_code == 204


def test_an_installation_served_over_https_only_accepts_its_https_origin(
    admin: Browser, runtime: Runtime
) -> None:
    https_only = Browser(
        create_app(
            runtime_factory=lambda: runtime,
            access_check=require_session,
            http_settings=HttpSettings(secure_cookies=True),
        )
    )
    https_only.http.cookies.update(admin.http.cookies)

    refused = https_only.post("/auth/sign-out", headers={"Origin": "http://testserver"})
    accepted = https_only.post("/auth/sign-out", headers={"Origin": "https://testserver"})

    assert (refused.status_code, accepted.status_code) == (403, 204)
