"""Changing a password: the current one is required, and other browsers are signed out."""

from __future__ import annotations

from collections.abc import Callable

from account_helpers import ADMIN_PASSWORD, Browser
from groundscribe.accounts.errors import WrongPassword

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
        {"detail": str(WrongPassword())},
    )
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_the_new_password_must_meet_the_rules(admin: Browser, browser: Browser) -> None:
    too_short = _change(admin, ADMIN_PASSWORD, "short")
    too_long = _change(admin, ADMIN_PASSWORD, "x" * 257)
    same_as_name = _change(admin, ADMIN_PASSWORD, "ADMIN")

    assert [status for status, _ in (too_short, too_long, same_as_name)] == [422, 422, 422]
    assert too_long[1] == {"detail": "The password must be at most 256 characters long."}
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_changing_a_password_needs_a_session(browser: Browser) -> None:
    assert _change(browser, ADMIN_PASSWORD, NEW_PASSWORD)[0] == 401
