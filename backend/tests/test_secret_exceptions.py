"""What an exception says when it is logged, printed or shown: never a value it was handling."""

from __future__ import annotations

import traceback
from datetime import UTC, datetime

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.app import bootstrap
from groundscribe.app.runtime import Runtime
from groundscribe.db import create_engine
from secret_scan import ACCOUNT_PASSWORD, DATABASE_PASSWORD, Secret, find_leaks

A_HASH = "$argon2id$v=19$m=8,t=1,p=1$c2VudGluZWwtc2FsdA$c2VudGluZWwtaGFzaC1kaWdlc3Q"


def test_a_failed_statement_does_not_quote_the_values_it_was_given(runtime: Runtime) -> None:
    """A hash is a password's stand-in, and it is what an ``INSERT`` or an ``UPDATE`` carries."""
    broken = User(
        id="u1",
        login=None,
        display_name=ACCOUNT_PASSWORD,
        password_hash=A_HASH,
        role=Role.USER,
        created_at=datetime(2026, 3, 4, tzinfo=UTC),
    )

    with pytest.raises(IntegrityError) as failure, runtime.transaction() as session:
        session.add(broken)

    shown = "".join(traceback.format_exception(failure.value))
    secrets = [Secret("stored hash", A_HASH), Secret("password", ACCOUNT_PASSWORD)]
    assert "INSERT INTO users" in shown
    assert not find_leaks(secrets, {"str": str(failure.value), "traceback": shown})


@pytest.mark.parametrize("separately", [False, True], ids=["in the url", "apart from it"])
def test_an_unreachable_database_is_reported_without_its_password(
    monkeypatch: pytest.MonkeyPatch, separately: bool
) -> None:
    pytest.importorskip("psycopg")
    address = "postgresql+psycopg://groundscribe{password}@127.0.0.1:1/groundscribe"
    monkeypatch.setenv(
        bootstrap.DATABASE_URL_ENV,
        address.format(password="" if separately else f":{DATABASE_PASSWORD}"),
    )
    monkeypatch.setenv(bootstrap.DATABASE_PASSWORD_ENV, DATABASE_PASSWORD if separately else "")
    engine = create_engine(bootstrap.database_url())

    with pytest.raises(OperationalError) as failure:
        engine.connect()

    shown = [
        repr(engine),
        str(engine.url),
        str(failure.value),
        "".join(traceback.format_exception(failure.value)),
    ]
    assert engine.url.password == DATABASE_PASSWORD
    assert not find_leaks(
        [Secret("database password", DATABASE_PASSWORD)],
        {str(number): text for number, text in enumerate(shown)},
    )
