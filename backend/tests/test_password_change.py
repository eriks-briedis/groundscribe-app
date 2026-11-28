"""Changing a password: the current one is required, and other browsers are signed out."""

from __future__ import annotations

from collections.abc import Callable

from account_helpers import ADMIN_PASSWORD, Browser
from groundscribe.accounts.errors import WrongPassword
from groundscribe.accounts.throttle import LOGIN_FAILURE_LIMIT, WINDOW

NEW_PASSWORD = "a brand new passphrase"


def _change(browser: Browser, current: str, new: str) -> tuple[int, object]:
    response = browser.post(
        "/auth/password", json={"current_password": current, "new_password": new}
    )
    return response.status_code, response.json() if response.content else None


def test_changing_the_password_replaces_it(admin: Browser, browser: Browser) -> None:
    assert _change(admin, ADMIN_PASSWORD, NEW_PASSWORD) == (204, None)

    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 401
    assert browser.sign_in("admin", NEW_PASSWORD).status_code == 200


def test_changing_the_password_signs_out_the_other_browsers_only(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    elsewhere = new_browser()
    elsewhere.sign_in("admin", ADMIN_PASSWORD)

    _change(admin, ADMIN_PASSWORD, NEW_PASSWORD)

    assert admin.user() is not None
    assert elsewhere.user() is None


def test_the_current_password_must_be_right(admin: Browser, browser: Browser) -> None:
    assert _change(admin, "not the password", NEW_PASSWORD) == (
        400,
        {"detail": str(WrongPassword()), "field": "current_password"},
    )
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_the_new_password_must_meet_the_rules(admin: Browser, browser: Browser) -> None:
    too_short = _change(admin, ADMIN_PASSWORD, "short")
    too_long = _change(admin, ADMIN_PASSWORD, "x" * 257)
    same_as_name = _change(admin, ADMIN_PASSWORD, "ADMIN")

    assert [status for status, _ in (too_short, too_long, same_as_name)] == [422, 422, 422]
    assert too_long[1] == {
        "detail": "The password must be at most 256 characters long.",
        "field": "new_password",
    }
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_changing_a_password_needs_a_session(browser: Browser) -> None:
    assert _change(browser, ADMIN_PASSWORD, NEW_PASSWORD)[0] == 401


def test_a_refused_password_change_names_the_input_at_fault(admin: Browser) -> None:
    wrong = _change(admin, "not the password", NEW_PASSWORD)
    weak = _change(admin, ADMIN_PASSWORD, "short")

    assert wrong == (400, {"detail": str(WrongPassword()), "field": "current_password"})
    assert weak[1] == {
        "detail": "The password must be at least 12 characters long.",
        "field": "new_password",
    }


def test_wrong_current_passwords_are_paused_like_failed_sign_ins(admin: Browser) -> None:
    for _ in range(LOGIN_FAILURE_LIMIT):
        assert _change(admin, "not the password", NEW_PASSWORD)[0] == 400

    response = admin.post(
        "/auth/password",
        json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) == int(WINDOW.total_seconds())
    assert response.json()["field"] == "current_password"
    assert admin.user() is not None


def test_a_right_current_password_clears_the_count_of_wrong_ones(admin: Browser) -> None:
    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        _change(admin, "not the password", NEW_PASSWORD)
    assert _change(admin, ADMIN_PASSWORD, NEW_PASSWORD) == (204, None)

    for _ in range(LOGIN_FAILURE_LIMIT - 1):
        assert _change(admin, "not the password", "yet another long one")[0] == 400
