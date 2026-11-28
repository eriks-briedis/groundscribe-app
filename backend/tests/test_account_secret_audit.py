"""A whole account lifecycle: no password, token or hash may reach a log or a response.

The sweep collects every secret the flow produced, from the browsers and from
the database, and looks for each one in everything that was logged and in every
response body, rather than in the places a leak is expected.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import select

from account_helpers import (
    ADMIN_PASSWORD,
    WRITER_PASSWORD,
    WRITER_TWO_PASSWORD,
    Browser,
    enrol,
)
from groundscribe.accounts.models import SetupToken, User, UserSession
from groundscribe.accounts.throttle import LOGIN_FAILURE_LIMIT
from groundscribe.api.csrf import CSRF_COOKIE
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime
from log_helpers import Captured

NEW_PASSWORD = "a brand new passphrase"
MISTYPED = "typed-a-password-as-the-name"


class Lifecycle:
    """What a full run through the account features left behind."""

    def __init__(self) -> None:
        self.browsers: list[Browser] = []
        self.passwords = [ADMIN_PASSWORD, WRITER_PASSWORD, WRITER_TWO_PASSWORD, NEW_PASSWORD]
        self.session_tokens: list[str] = []
        self.csrf_tokens: list[str] = []
        self.link_tokens: list[str] = []
        self.hashes: list[str] = []

    def bodies(self) -> list[tuple[str, str]]:
        return [
            (f"{response.request.method} {response.request.url.path}", response.text)
            for browser in self.browsers
            for response in browser.history
        ]


@pytest.fixture
def lifecycle(
    new_browser: Callable[..., Browser], runtime: Runtime, captured: Captured
) -> Lifecycle:
    run = Lifecycle()

    def browser() -> Browser:
        opened = new_browser()
        run.browsers.append(opened)
        return opened

    def remember_session(of: Browser) -> None:
        run.session_tokens.append(of.http.cookies[SESSION_COOKIE])

    admin, writer, elsewhere, stranger = browser(), browser(), browser(), browser()
    admin.setup_admin()
    remember_session(admin)

    created = admin.create_user()
    run.link_tokens.append(created["setup_token"])
    writer.get(f"/setup/tokens/{created['setup_token']}")
    writer.use_setup_link(created["setup_token"], WRITER_PASSWORD)
    remember_session(writer)
    enrol(admin, browser(), login="writer2", password=WRITER_TWO_PASSWORD)

    elsewhere.sign_in("writer", WRITER_PASSWORD)
    remember_session(elsewhere)
    writer.post(
        "/auth/password",
        json={"current_password": WRITER_PASSWORD, "new_password": NEW_PASSWORD},
    )
    writer.get("/auth/sessions")
    writer.post("/auth/sessions/revoke-others")

    stranger.sign_in(MISTYPED, "some long password")
    for _ in range(LOGIN_FAILURE_LIMIT):
        stranger.sign_in("writer2", "not the password")
    stranger.sign_in("writer2", WRITER_TWO_PASSWORD)

    writer_id = created["user"]["id"]
    admin.post(f"/admin/users/{writer_id}/disable")
    stranger.sign_in("writer", NEW_PASSWORD)
    admin.post(f"/admin/users/{writer_id}/enable")
    reset = admin.post(f"/admin/users/{writer_id}/reset").json()
    run.link_tokens.append(reset["setup_token"])
    admin.get("/admin/users")
    admin.post("/auth/sign-out")

    run.csrf_tokens = [opened.http.cookies[CSRF_COOKIE] for opened in run.browsers]
    with runtime.read_transaction() as session:
        run.hashes = [
            *(value for value in session.scalars(select(User.password_hash)) if value),
            *session.scalars(select(UserSession.token_hash)),
            *session.scalars(select(SetupToken.token_hash)),
        ]
    return run


def test_the_lifecycle_logged_every_kind_of_account_event(
    lifecycle: Lifecycle, captured: Captured
) -> None:
    assert set(captured.events()) == {
        "account.created",
        "account.password_set",
        "account.password_changed",
        "account.disabled",
        "account.enabled",
        "account.reset_issued",
        "session.revoked",
        "sign_in.succeeded",
        "sign_in.failed",
        "sign_in.locked",
    }


def test_no_log_line_holds_a_password_a_token_or_a_hash(
    lifecycle: Lifecycle, captured: Captured
) -> None:
    logged = captured.received() + " ".join(str(line) for line in captured.lines())
    secrets = [
        *lifecycle.passwords,
        *lifecycle.session_tokens,
        *lifecycle.csrf_tokens,
        *lifecycle.link_tokens,
        *lifecycle.hashes,
    ]

    assert len(captured.records) > 15
    assert len(secrets) > 15
    assert not [secret for secret in secrets if secret in logged]


def test_a_name_typed_at_sign_in_is_not_logged(lifecycle: Lifecycle, captured: Captured) -> None:
    """People type their password into the name field; a log must not keep it."""
    assert MISTYPED not in captured.received()


def test_log_lines_say_who_they_are_about(lifecycle: Lifecycle, captured: Captured) -> None:
    by_event = {line["event"]: line for line in captured.lines()}

    assert by_event["account.disabled"]["user_id"] != by_event["account.disabled"]["actor_id"]
    assert by_event["sign_in.succeeded"]["client_address"] == "testclient"
    assert by_event["session.revoked"]["sessions"] >= 1


def test_no_response_body_holds_a_password_a_session_token_or_a_hash(
    lifecycle: Lifecycle,
) -> None:
    bodies = lifecycle.bodies()
    secrets = [*lifecycle.passwords, *lifecycle.session_tokens, *lifecycle.hashes]

    assert len(bodies) > 20
    assert not [(route, secret) for route, body in bodies for secret in secrets if secret in body]


def test_a_link_token_appears_only_in_the_response_that_issued_it(lifecycle: Lifecycle) -> None:
    carrying = sorted(
        route
        for route, body in lifecycle.bodies()
        if any(token in body for token in lifecycle.link_tokens)
    )

    assert len(carrying) == len(lifecycle.link_tokens) == 2
    assert carrying[0] == "POST /admin/users"
    assert carrying[1].startswith("POST /admin/users/") and carrying[1].endswith("/reset")


def test_no_response_field_is_named_for_a_hash(lifecycle: Lifecycle) -> None:
    assert not [route for route, body in lifecycle.bodies() if "hash" in body.lower()]
