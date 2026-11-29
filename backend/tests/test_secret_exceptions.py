"""What an exception says when it is logged, printed or shown: never a value it was handling."""

from __future__ import annotations

import logging
import traceback
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    insert,
    text,
    update,
)
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.sql import Executable

from groundscribe.accounts.enums import Role
from groundscribe.accounts.models import User
from groundscribe.api.app import CONTENTION_MARKERS
from groundscribe.app import bootstrap
from groundscribe.app.runtime import Runtime
from groundscribe.db import create_engine, is_unique_violation
from log_helpers import Captured
from secret_scan import ACCOUNT_PASSWORD, DATABASE_PASSWORD, Secret, find_leaks

#: Obviously fake, and in no table, column or constraint name below.
ROW_VALUE = "sentinel-row-value-Rk4tWm8Y"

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


PROBE = MetaData()
PARENTS = Table("probe_parents", PROBE, Column("id", String(64), primary_key=True))
ROWS = Table(
    "probe_rows",
    PROBE,
    Column("id", String(64), primary_key=True),
    Column("login", String(64), nullable=False),
    Column("parent_id", String(64), ForeignKey("probe_parents.id", name="fk_probe_rows_parent")),
    Column("code", String(64)),
    UniqueConstraint("login", name="uq_probe_rows_login"),
    CheckConstraint("length(code) <= 8", name="ck_probe_rows_code_short"),
)


@dataclass(frozen=True)
class Refusal:
    """A statement a database refuses, the SQLSTATE PostgreSQL gives it, and what it names."""

    statement: Executable
    sqlstate: str
    names: str


#: Each statement carries ``ROW_VALUE`` in the row it writes.
REFUSALS = {
    "unique violation on insert": Refusal(
        insert(ROWS).values(id="second", login=ROW_VALUE), "23505", "uq_probe_rows_login"
    ),
    "unique violation on update": Refusal(
        update(ROWS).where(ROWS.c.id == "other").values(login=ROW_VALUE),
        "23505",
        "uq_probe_rows_login",
    ),
    "not-null violation": Refusal(
        insert(ROWS).values(id="third", login=None, code=ROW_VALUE[:8], parent_id=ROW_VALUE[:8]),
        "23502",
        "login",
    ),
    "foreign-key violation": Refusal(
        insert(ROWS).values(id="fourth", login=f"{ROW_VALUE}-4", parent_id=ROW_VALUE),
        "23503",
        "fk_probe_rows_parent",
    ),
    "check violation": Refusal(
        insert(ROWS).values(id="fifth", login=f"{ROW_VALUE}-5", code=ROW_VALUE),
        "23514",
        "ck_probe_rows_code_short",
    ),
}


@pytest.fixture
def probe(file_engine: Engine) -> Iterator[Engine]:
    """The database with two rows in a table of constraints, ``ROW_VALUE`` the login of one."""
    PROBE.create_all(file_engine)
    with file_engine.begin() as connection:
        connection.execute(
            insert(ROWS), [{"id": "first", "login": ROW_VALUE}, {"id": "other", "login": "someone"}]
        )
    try:
        yield file_engine
    finally:
        PROBE.drop_all(file_engine)


def _refused(engine: Engine, statement: Executable) -> DBAPIError:
    with pytest.raises(DBAPIError) as failure, engine.begin() as connection:
        connection.execute(statement)
    return failure.value


@pytest.mark.parametrize("case", REFUSALS)
def test_a_refused_row_is_not_quoted_by_the_error_that_refuses_it(
    probe: Engine, logged_everywhere: Captured, case: str
) -> None:
    refusal = REFUSALS[case]

    failure = _refused(probe, refusal.statement)

    logging.getLogger("probe").error("the statement failed", exc_info=failure)
    shown = {
        "str": str(failure),
        "repr": repr(failure),
        "str of the driver's error": str(failure.orig),
        "repr of the driver's error": repr(failure.orig),
        "traceback": "".join(traceback.format_exception(failure)),
        "log": logged_everywhere.everything(),
    }
    assert isinstance(failure, IntegrityError)
    assert not find_leaks([Secret("row value", ROW_VALUE, fragments=True)], shown)
    assert is_unique_violation(failure) is (refusal.sqlstate == "23505")
    if probe.dialect.name == "postgresql":
        assert getattr(failure.orig, "sqlstate", None) == refusal.sqlstate
        assert refusal.names in str(failure.orig)


def test_a_value_the_database_cannot_read_is_not_quoted_either(
    probe: Engine, postgres_only: None, logged_everywhere: Captured
) -> None:
    """PostgreSQL's own message for a malformed value repeats the value."""
    with pytest.raises(DBAPIError) as failure, probe.begin() as connection:
        connection.execute(text("SELECT CAST(:value AS integer)"), {"value": ROW_VALUE})

    shown = {
        "str": str(failure.value),
        "repr": repr(failure.value),
        "traceback": "".join(traceback.format_exception(failure.value)),
    }
    assert getattr(failure.value.orig, "sqlstate", None) == "22P02"
    assert not find_leaks([Secret("row value", ROW_VALUE, fragments=True)], shown)


def test_a_statement_that_waited_too_long_for_a_lock_is_still_told_apart(
    probe: Engine, postgres_only: None
) -> None:
    """The API answers 503 for contention by reading the driver's words (``CONTENTION_MARKERS``)."""
    with probe.begin() as holder, pytest.raises(OperationalError) as failure:
        holder.execute(text("LOCK TABLE probe_rows IN ACCESS EXCLUSIVE MODE"))
        with probe.begin() as waiter:
            waiter.execute(text("SET LOCAL lock_timeout = '100ms'"))
            waiter.execute(update(ROWS).values(code="x"))

    assert any(marker in str(failure.value.orig).lower() for marker in CONTENTION_MARKERS)
