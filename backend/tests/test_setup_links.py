"""One-time links: what they show, that they work once, and that they expire."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import select

from account_helpers import (
    ADMIN_PASSWORD,
    WRITER_PASSWORD,
    Browser,
    SteppedClock,
    enrol,
)
from groundscribe.accounts.errors import NotFound
from groundscribe.accounts.models import SetupToken
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.setup_tokens import SetupTokens
from groundscribe.accounts.tokens import hash_token
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime

LIFETIME_HOURS = AccountSettings().setup_token_lifetime.total_seconds() / 3600
DEAD_LINK = {"detail": "This link is not valid. It may have been used already, or expired."}
NEW_PASSWORD = "a brand new passphrase"


def test_a_setup_link_says_whose_password_it_sets(admin: Browser, browser: Browser) -> None:
    token = admin.create_user()["setup_token"]

    response = browser.get(f"/setup/tokens/{token}")

    assert response.status_code == 200
    assert response.json() == {"display_name": "Writer", "login": "writer", "purpose": "setup"}


def test_an_unknown_link_is_404(browser: Browser) -> None:
    looked_at = browser.get("/setup/tokens/not-a-real-token")
    used = browser.use_setup_link("not-a-real-token", WRITER_PASSWORD)

    assert (looked_at.status_code, looked_at.json()) == (404, DEAD_LINK)
    assert (used.status_code, used.json()) == (404, DEAD_LINK)


def test_using_a_link_sets_the_password_and_signs_the_browser_in(
    admin: Browser, browser: Browser
) -> None:
    token = admin.create_user()["setup_token"]

    response = browser.use_setup_link(token, WRITER_PASSWORD)

    assert response.status_code == 200
    assert response.json()["login"] == "writer"
    assert SESSION_COOKIE in response.cookies
    assert browser.user() == response.json()
    assert admin.get("/admin/users").json()[1]["status"] == "active"


def test_a_link_works_once(
    admin: Browser, browser: Browser, new_browser: Callable[..., Browser]
) -> None:
    token = admin.create_user()["setup_token"]
    browser.use_setup_link(token, WRITER_PASSWORD)
    second = new_browser()

    again = second.use_setup_link(token, NEW_PASSWORD)

    assert (again.status_code, again.json()) == (404, DEAD_LINK)
    assert second.get(f"/setup/tokens/{token}").status_code == 404
    assert second.sign_in("writer", NEW_PASSWORD).status_code == 401
    assert second.sign_in("writer", WRITER_PASSWORD).status_code == 200


def test_a_link_expires(admin: Browser, browser: Browser, clock: SteppedClock) -> None:
    created = admin.create_user()
    token = created["setup_token"]

    clock.advance(hours=LIFETIME_HOURS, seconds=-1)
    assert browser.get(f"/setup/tokens/{token}").status_code == 200
    clock.advance(seconds=1)

    assert clock.now.isoformat().replace("+00:00", "Z") == created["expires_at"]
    assert browser.get(f"/setup/tokens/{token}").status_code == 404
    assert browser.use_setup_link(token, WRITER_PASSWORD).status_code == 404


def test_a_weak_password_leaves_the_link_usable(admin: Browser, browser: Browser) -> None:
    token = admin.create_user()["setup_token"]

    refused = browser.use_setup_link(token, "writer")

    assert refused.status_code == 422
    assert SESSION_COOKIE not in refused.cookies
    assert browser.use_setup_link(token, WRITER_PASSWORD).status_code == 200


def test_issuing_a_new_link_stops_the_earlier_one(admin: Browser, browser: Browser) -> None:
    created = admin.create_user()
    newer = admin.post(f"/admin/users/{created['user']['id']}/reset").json()

    assert newer["setup_token"] != created["setup_token"]
    assert browser.get(f"/setup/tokens/{created['setup_token']}").status_code == 404
    assert browser.get(f"/setup/tokens/{newer['setup_token']}").json()["purpose"] == "setup"


def test_a_reset_link_ends_every_session_of_the_account_and_opens_one(
    admin: Browser, new_browser: Callable[..., Browser]
) -> None:
    signed_in_before = [new_browser(), new_browser()]
    writer = enrol(admin, signed_in_before[0])
    signed_in_before[1].sign_in("writer", WRITER_PASSWORD)
    reset = admin.post(f"/admin/users/{writer['id']}/reset").json()
    signed_in_before[1].sign_in("writer", WRITER_PASSWORD)
    recovering = new_browser()

    link = recovering.get(f"/setup/tokens/{reset['setup_token']}").json()
    response = recovering.use_setup_link(reset["setup_token"], NEW_PASSWORD)

    assert link["purpose"] == "reset"
    assert response.status_code == 200
    assert [browser.user() for browser in signed_in_before] == [None, None]
    assert recovering.user() == writer
    assert new_browser().sign_in("writer", WRITER_PASSWORD).status_code == 401


def test_a_link_for_a_disabled_account_does_not_work(admin: Browser, browser: Browser) -> None:
    created = admin.create_user()
    admin.post(f"/admin/users/{created['user']['id']}/disable")

    assert browser.get(f"/setup/tokens/{created['setup_token']}").status_code == 404
    assert browser.use_setup_link(created["setup_token"], WRITER_PASSWORD).status_code == 404


def test_only_the_hash_of_a_link_token_is_stored(admin: Browser, runtime: Runtime) -> None:
    token = admin.create_user()["setup_token"]

    with runtime.read_transaction() as session:
        (row,) = session.scalars(select(SetupToken)).all()

    assert row.token_hash == hash_token(token)
    assert token not in repr(vars(row))
    assert admin.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_a_link_spent_by_another_request_first_cannot_be_spent_again(
    admin: Browser, runtime: Runtime
) -> None:
    token = admin.create_user()["setup_token"]
    settings, clock = runtime.account_settings, runtime.clock

    with runtime.transaction() as session:
        tokens = SetupTokens(session, settings=settings, clock=clock)
        row, _ = tokens.find(token)
        tokens.mark_used(row)
        with pytest.raises(NotFound, match="not valid"):
            tokens.mark_used(row)
