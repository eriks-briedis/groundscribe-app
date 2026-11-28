"""Account rules that must hold when two requests arrive at the same moment."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from account_helpers import ADMIN_PASSWORD, WRITER_PASSWORD, cheap_passwords, make_runtime
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import Role
from groundscribe.accounts.errors import AccountError, Conflict, InvalidCredentials, NotFound
from groundscribe.accounts.first_run import create_first_administrator
from groundscribe.accounts.management import AccountManager
from groundscribe.accounts.models import User
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.setup_links import redeem_link
from groundscribe.accounts.sign_in import sign_in
from groundscribe.accounts.throttle import LOGIN_FAILURE_LIMIT
from groundscribe.app.runtime import Runtime

#: Long enough for every thread to reach the same point; short enough to wait
#: out on a database that lets only one of them get there.
MEET_SECONDS = 1.0


def _meet(barrier: threading.Barrier) -> None:
    """Wait for the other threads, or go on alone if they cannot get this far."""
    try:
        barrier.wait(timeout=MEET_SECONDS)
    except threading.BrokenBarrierError:
        return


class SlowPasswords(Passwords):
    """Counts verifications, and holds every caller at the hashing step until all are there."""

    def __init__(self, callers: int) -> None:
        self._real = cheap_passwords()
        self._barrier = threading.Barrier(callers)
        self._count = threading.Lock()
        self.verified = 0

    def hash(self, password: str) -> str:
        _meet(self._barrier)
        return self._real.hash(password)

    def verify(self, stored: str | None, password: str) -> bool:
        with self._count:
            self.verified += 1
        _meet(self._barrier)
        return self._real.verify(stored, password)

    def needs_rehash(self, stored: str) -> bool:
        return False


def _together(calls: list[Callable[[], object]]) -> list[object]:
    """Run ``calls`` at once; each one's result, or the refusal it raised."""
    outcomes: list[object] = [None] * len(calls)

    def run(index: int) -> None:
        try:
            outcomes[index] = calls[index]()
        except AccountError as refusal:
            outcomes[index] = refusal

    threads = [threading.Thread(target=run, args=(index,)) for index in range(len(calls))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    return outcomes


def _add_administrator(runtime: Runtime, login: str) -> User:
    with runtime.transaction() as session:
        return UserDirectory(session, clock=runtime.clock).create(
            display_name=login,
            login=login,
            role=Role.ADMINISTRATOR,
            password_hash=cheap_passwords().hash(ADMIN_PASSWORD),
        )


def _active_administrators(runtime: Runtime) -> int:
    with runtime.read_transaction() as session:
        return int(
            session.scalar(
                select(func.count()).where(
                    User.role == Role.ADMINISTRATOR, User.disabled_at.is_(None)
                )
            )
            or 0
        )


def test_wrong_guesses_made_at_once_are_verified_no_more_often_than_the_limit(
    file_engine: Engine, tmp_path: Path
) -> None:
    guesses = LOGIN_FAILURE_LIMIT * 3
    passwords = SlowPasswords(callers=guesses)
    runtime = make_runtime(file_engine, tmp_path, passwords=passwords)
    _add_administrator(runtime, "admin")

    outcomes = _together(
        [
            lambda: sign_in(
                runtime,
                login="admin",
                password="not the password",
                client_address="192.0.2.1",
                user_agent="",
            )
        ]
        * guesses
    )

    assert passwords.verified <= LOGIN_FAILURE_LIMIT
    assert sum(isinstance(outcome, InvalidCredentials) for outcome in outcomes) == (
        LOGIN_FAILURE_LIMIT
    )


def test_two_first_runs_at_once_create_one_administrator(
    file_engine: Engine, tmp_path: Path
) -> None:
    runtime = make_runtime(file_engine, tmp_path, passwords=SlowPasswords(callers=2))

    def first_run(login: str) -> Callable[[], object]:
        return lambda: create_first_administrator(
            runtime,
            display_name=login,
            login=login,
            password=ADMIN_PASSWORD,
            user_agent="",
        )

    outcomes = _together([first_run("admin"), first_run("other-admin")])

    assert sum(isinstance(outcome, Conflict) for outcome in outcomes) == 1
    assert _active_administrators(runtime) == 1


def test_a_link_used_twice_at_once_sets_one_password(file_engine: Engine, tmp_path: Path) -> None:
    runtime = make_runtime(file_engine, tmp_path, passwords=SlowPasswords(callers=2))
    admin = _add_administrator(runtime, "admin")
    with runtime.transaction() as session:
        _, issued = AccountManager(
            session, settings=runtime.account_settings, clock=runtime.clock
        ).create(display_name="Writer", login="writer", role=Role.USER, actor=admin)

    outcomes = _together(
        [
            lambda: redeem_link(runtime, issued.token, password=WRITER_PASSWORD, user_agent=""),
            lambda: redeem_link(runtime, issued.token, password="another long one", user_agent=""),
        ]
    )

    assert sum(isinstance(outcome, NotFound) for outcome in outcomes) == 1


def test_two_administrators_disabling_each_other_leave_one_who_can_sign_in(
    file_engine: Engine, tmp_path: Path
) -> None:
    runtime = make_runtime(file_engine, tmp_path)
    first, second = _add_administrator(runtime, "admin"), _add_administrator(runtime, "admin-two")
    both_loaded = threading.Barrier(2)

    def disable(target: User, actor: User) -> Callable[[], object]:
        def call() -> None:
            with runtime.transaction() as session:
                loaded = UserDirectory(session, clock=runtime.clock).get(target.id)
                _meet(both_loaded)
                AccountManager(
                    session, settings=runtime.account_settings, clock=runtime.clock
                ).disable(loaded, actor=actor)

        return call

    outcomes = _together([disable(second, first), disable(first, second)])

    assert _active_administrators(runtime) == 1
    assert sum(isinstance(outcome, AccountError) for outcome in outcomes) == 1


def test_a_sign_in_name_taken_between_the_check_and_the_write_is_a_conflict(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_administrator(runtime, "admin")
    monkeypatch.setattr(UserDirectory, "by_login", lambda _self, _login: None)

    with (
        pytest.raises(Conflict, match="already in use") as refusal,
        runtime.transaction() as session,
    ):
        UserDirectory(session, clock=runtime.clock).create(
            display_name="Admin", login="admin", role=Role.USER
        )

    assert refusal.value.field == "login"
