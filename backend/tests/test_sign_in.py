"""Signing in: one answer for every failure, and a pause after repeated ones."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from argon2 import PasswordHasher
from sqlalchemy import func, select

from account_helpers import (
    ADMIN_PASSWORD,
    WRITER_PASSWORD,
    WRITER_TWO_PASSWORD,
    Browser,
    SteppedClock,
    enrol,
    make_runtime,
)
from groundscribe.accounts.errors import AccountDisabled, InvalidCredentials, TooManyAttempts
from groundscribe.accounts.models import SignInAttempt, User
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.sign_in import sign_in
from groundscribe.accounts.throttle import (
    ADDRESS_FAILURE_LIMIT,
    LOGIN_FAILURE_LIMIT,
    RETENTION,
    WINDOW,
)
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.http import HttpSettings
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.app.runtime import Runtime

GENERIC = {"detail": str(InvalidCredentials())}
WINDOW_SECONDS = int(WINDOW.total_seconds())


def _fail(browser: Browser, login: str, times: int = 1) -> None:
    for _ in range(times):
        assert browser.sign_in(login, "not the password").status_code == 401


def _attempts(runtime: Runtime) -> list[tuple[str, bool]]:
    with runtime.read_transaction() as session:
        rows = session.scalars(select(SignInAttempt).order_by(SignInAttempt.attempted_at))
        return [(row.login, row.succeeded) for row in rows]


# ---------------------------------------------------------------- outcomes


def test_the_right_password_signs_in_and_sets_the_session_cookie(
    admin: Browser, browser: Browser
) -> None:
    response = browser.sign_in("Admin", ADMIN_PASSWORD)

    assert response.status_code == 200
    assert response.json()["login"] == "admin"
    assert SESSION_COOKIE in response.cookies
    assert browser.user() == response.json()


def test_every_kind_of_failure_gives_the_same_answer(
    admin: Browser, browser: Browser, new_browser: Callable[..., Browser]
) -> None:
    admin.create_user("pending", "Writer")
    disabled = enrol(admin, new_browser(), login="writer2", password=WRITER_TWO_PASSWORD)
    admin.post(f"/admin/users/{disabled['id']}/disable")

    answers = [
        browser.sign_in("nobody", "some long password"),
        browser.sign_in("admin", "not the password"),
        browser.sign_in("pending", "some long password"),
        browser.sign_in("writer2", "not the password"),
    ]

    assert [(answer.status_code, answer.json()) for answer in answers] == [(401, GENERIC)] * 4
    assert all(SESSION_COOKIE not in answer.cookies for answer in answers)


def test_a_disabled_account_with_the_correct_password_is_told_it_is_disabled(
    admin: Browser, browser: Browser, new_browser: Callable[..., Browser]
) -> None:
    writer = enrol(admin, new_browser())
    admin.post(f"/admin/users/{writer['id']}/disable")

    response = browser.sign_in("writer", WRITER_PASSWORD)

    assert response.status_code == 403
    assert response.json() == {"detail": str(AccountDisabled())}
    assert SESSION_COOKIE not in response.cookies


def test_an_unknown_name_costs_one_password_verification_like_a_known_one(
    admin: Browser, browser: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    verified: list[str | None] = []
    real = Passwords.verify

    def spy(self: Passwords, stored: str | None, password: str) -> bool:
        verified.append(stored)
        return real(self, stored, password)

    monkeypatch.setattr(Passwords, "verify", spy)

    browser.sign_in("nobody", "some long password")
    browser.sign_in("admin", "not the password")

    assert len(verified) == 2
    assert verified[0] is None
    assert verified[1] is not None


def test_a_password_too_long_to_be_valid_is_just_a_failed_sign_in(
    admin: Browser, browser: Browser
) -> None:
    response = browser.sign_in("admin", "x" * 300)

    assert (response.status_code, response.json()) == (401, GENERIC)


def test_a_hash_made_with_old_parameters_is_replaced_on_sign_in(
    tmp_path: Path, admin: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    stronger = make_runtime(
        runtime.engine,
        tmp_path,
        clock=clock,
        passwords=Passwords(PasswordHasher(time_cost=2, memory_cost=16, parallelism=1)),
    )
    with runtime.read_transaction() as session:
        before = session.scalars(select(User.password_hash)).one()

    sign_in(stronger, login="admin", password=ADMIN_PASSWORD, client_address="a", user_agent="")

    with runtime.read_transaction() as session:
        after = session.scalars(select(User.password_hash)).one()
    assert before is not None and after is not None
    assert after != before
    assert not stronger.passwords.needs_rehash(after)
    assert stronger.passwords.verify(after, ADMIN_PASSWORD)


def test_a_current_hash_is_left_alone_on_sign_in(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    with runtime.read_transaction() as session:
        before = session.scalars(select(User.password_hash)).one()

    browser.sign_in("admin", ADMIN_PASSWORD)

    with runtime.read_transaction() as session:
        assert session.scalars(select(User.password_hash)).one() == before


# ---------------------------------------------------------------- throttling


def test_five_failures_pause_sign_in_for_that_name_even_with_the_right_password(
    admin: Browser, browser: Browser
) -> None:
    _fail(browser, "admin", LOGIN_FAILURE_LIMIT)

    paused = browser.sign_in("admin", ADMIN_PASSWORD)

    assert paused.status_code == 429
    assert paused.json() == {"detail": str(TooManyAttempts(WINDOW))}
    assert paused.headers["Retry-After"] == str(WINDOW_SECONDS)
    assert SESSION_COOKIE not in paused.cookies


def test_a_pause_ends_by_itself_after_fifteen_minutes(
    admin: Browser, browser: Browser, clock: SteppedClock
) -> None:
    _fail(browser, "admin", LOGIN_FAILURE_LIMIT)

    clock.advance(seconds=WINDOW_SECONDS - 60)
    still_paused = browser.sign_in("admin", ADMIN_PASSWORD)
    clock.advance(seconds=60)
    reopened = browser.sign_in("admin", ADMIN_PASSWORD)

    assert still_paused.status_code == 429
    assert still_paused.headers["Retry-After"] == "60"
    assert reopened.status_code == 200


def test_attempts_made_during_a_pause_do_not_extend_it(
    admin: Browser, browser: Browser, clock: SteppedClock, runtime: Runtime
) -> None:
    _fail(browser, "admin", LOGIN_FAILURE_LIMIT)

    clock.advance(minutes=10)
    for _ in range(3):
        assert browser.sign_in("admin", "not the password").status_code == 429
    clock.advance(minutes=5)

    assert len(_attempts(runtime)) == LOGIN_FAILURE_LIMIT
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_failures_spread_over_more_than_the_window_do_not_pause(
    admin: Browser, browser: Browser, clock: SteppedClock
) -> None:
    for _ in range(LOGIN_FAILURE_LIMIT + 2):
        _fail(browser, "admin")
        clock.advance(minutes=4)

    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_a_name_that_does_not_exist_is_paused_exactly_like_one_that_does(
    admin: Browser, browser: Browser
) -> None:
    _fail(browser, "nobody", LOGIN_FAILURE_LIMIT)

    assert browser.sign_in("nobody", "some long password").status_code == 429


def test_a_successful_sign_in_does_not_lift_another_persons_pause(
    admin: Browser, browser: Browser, new_browser: Callable[..., Browser]
) -> None:
    enrol(admin, new_browser())
    _fail(browser, "writer", LOGIN_FAILURE_LIMIT)

    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200
    assert browser.sign_in("writer", WRITER_PASSWORD).status_code == 429


def test_a_successful_sign_in_clears_the_count_for_its_own_name(
    admin: Browser, browser: Browser
) -> None:
    _fail(browser, "admin", LOGIN_FAILURE_LIMIT - 1)
    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200

    _fail(browser, "admin", LOGIN_FAILURE_LIMIT - 1)

    assert browser.sign_in("admin", ADMIN_PASSWORD).status_code == 200


def test_failures_from_one_address_pause_that_address_across_names(
    admin: Browser, runtime: Runtime
) -> None:
    behind_proxy = create_app(
        runtime_factory=lambda: runtime,
        access_check=require_session,
        http_settings=HttpSettings(trust_proxy=True),
    )
    noisy = Browser(behind_proxy)
    for attempt in range(ADDRESS_FAILURE_LIMIT):
        response = noisy.post(
            "/auth/sign-in",
            json={"login": f"guess{attempt}", "password": "not the password"},
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert response.status_code == 401

    def as_admin(address: str) -> int:
        return noisy.post(
            "/auth/sign-in",
            json={"login": "admin", "password": ADMIN_PASSWORD},
            headers={"X-Forwarded-For": address},
        ).status_code

    assert as_admin("203.0.113.9") == 429
    assert as_admin("198.51.100.7, 203.0.113.9") == 429
    assert as_admin("203.0.113.9, 198.51.100.7") == 200


def test_a_forwarded_address_is_ignored_unless_a_proxy_is_trusted(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    browser.post(
        "/auth/sign-in",
        json={"login": "admin", "password": "not the password"},
        headers={"X-Forwarded-For": "203.0.113.9"},
    )

    with runtime.read_transaction() as session:
        assert session.scalars(select(SignInAttempt.client_address)).all() == ["testclient"]


def test_attempts_are_recorded_by_a_digest_of_the_name_and_old_ones_are_pruned(
    admin: Browser, browser: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    _fail(browser, "  Nobody ")
    browser.sign_in("admin", ADMIN_PASSWORD)
    assert _attempts(runtime) == [
        (runtime.secrets.digest("nobody"), False),
        (runtime.secrets.digest("admin"), True),
    ]

    clock.advance(seconds=RETENTION.total_seconds() + 1)
    browser.sign_in("admin", ADMIN_PASSWORD)

    assert _attempts(runtime) == [(runtime.secrets.digest("admin"), True)]


def test_a_failed_attempt_is_recorded_although_the_request_is_refused(
    admin: Browser, browser: Browser, runtime: Runtime
) -> None:
    _fail(browser, "admin")

    with runtime.read_transaction() as session:
        assert session.scalar(select(func.count()).select_from(SignInAttempt)) == 1
