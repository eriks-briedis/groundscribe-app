"""First-run setup: open while there are no users, closed for good afterwards."""

from __future__ import annotations

from sqlalchemy import func, select

from account_helpers import ADMIN_PASSWORD, NEW_INSTALLATION, Browser
from groundscribe.accounts.first_run import SETUP_CLOSED
from groundscribe.accounts.models import User
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime

ADMIN = {"display_name": "Admin", "login": "admin", "password": ADMIN_PASSWORD}


def _user_count(runtime: Runtime) -> int:
    with runtime.read_transaction() as session:
        return session.scalar(select(func.count()).select_from(User)) or 0


def test_a_new_installation_has_no_users_and_says_setup_is_required(
    browser: Browser, runtime: Runtime
) -> None:
    assert _user_count(runtime) == 0
    assert browser.get("/auth/status").json() == NEW_INSTALLATION


def test_first_run_creates_the_administrator_and_signs_them_in(browser: Browser) -> None:
    response = browser.post("/setup/admin", json=ADMIN | {"login": " Admin "})

    assert response.status_code == 201
    created = response.json()
    assert created == {
        "id": created["id"],
        "login": "admin",
        "display_name": "Admin",
        "role": "administrator",
    }
    assert SESSION_COOKIE in response.cookies
    assert browser.get("/auth/status").json() == NEW_INSTALLATION | {
        "setup_required": False,
        "user": created,
    }


def test_first_run_closes_once_a_user_exists(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    again = browser.post("/setup/admin", json=ADMIN | {"login": "second"})

    assert again.status_code == 409
    assert again.json() == {"detail": SETUP_CLOSED}
    assert SESSION_COOKIE not in again.cookies
    assert _user_count(runtime) == 1


def test_first_run_stays_closed_when_the_only_user_is_disabled(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    with runtime.transaction() as session:
        session.scalars(select(User)).one().disabled_at = runtime.clock()

    assert browser.post("/setup/admin", json=ADMIN | {"login": "second"}).status_code == 409
    assert browser.get("/auth/status").json()["setup_required"] is False


def test_first_run_refuses_a_weak_password_and_creates_nobody(
    browser: Browser, runtime: Runtime
) -> None:
    response = browser.post("/setup/admin", json=ADMIN | {"password": "too short"})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "The password must be at least 12 characters long.",
        "field": "password",
    }
    assert _user_count(runtime) == 0
    assert browser.get("/auth/status").json()["setup_required"] is True


def test_first_run_refuses_a_malformed_sign_in_name(browser: Browser) -> None:
    response = browser.post("/setup/admin", json=ADMIN | {"login": "a b"})

    assert response.status_code == 422
    assert "sign-in name" in response.json()["detail"]
