"""Database engine factory and declarative base.

Kept deliberately provider-neutral: SQLite is the
local-dev store and PostgreSQL the concurrent one, so nothing here may rely on
SQLite-specific behaviour. The one SQLite-targeted tweak we *do* make goes the
other way — enabling foreign-key enforcement — so SQLite behaves like Postgres
and migration stays trivial.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Dialect, Engine, Enum, event, inspect, text
from sqlalchemy import create_engine as sa_create_engine
from sqlalchemy.engine import ExceptionContext, make_url
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from groundscribe.accounts.errors import NotFound

DEFAULT_URL = "sqlite+pysqlite:///:memory:"

#: The SQLSTATE PostgreSQL gives a unique constraint that refused a row.
_UNIQUE_VIOLATION = "23505"

#: The SQLSTATE class of a data exception (a value of the wrong form or size).
_DATA_EXCEPTION_CLASS = "22"


class Base(DeclarativeBase):
    """Declarative base shared by every ORM model in the project."""


#: Width of every enum column. Fixed rather than sized to the longest member, so
#: adding a longer member later is not a schema change.
ENUM_LENGTH = 32


def enum_column(enum_cls: type[Any]) -> Enum:
    """A portable, value-stored enum column type.

    ``native_enum=False`` renders a ``VARCHAR`` rather than a PostgreSQL native
    enum type, so adding a member never needs a type migration;
    ``values_callable`` stores the StrEnum *value* instead of its member name, so
    the database holds the same stable string the code uses.
    """
    return Enum(
        enum_cls,
        native_enum=False,
        length=ENUM_LENGTH,
        values_callable=lambda e: [m.value for m in e],
    )


class UTCDateTime(TypeDecorator[datetime]):
    """A timestamp column that stores and returns aware UTC instants everywhere.

    The column is ``TIMESTAMP WITH TIME ZONE`` where the database has one. On
    PostgreSQL a column without a zone would have the server convert each
    value to its own session time zone before dropping the offset, so the
    instant stored would depend on a server setting. SQLite has no such type:
    its DATETIME drops ``tzinfo`` on the way in and returns a naive value on the
    way out, so values are normalised to UTC before they are bound and the zone
    is put back when they are read.

    Naive input is rejected rather than assumed to be UTC: a caller that lost the
    zone has lost the instant, and quietly inventing one corrupts the record.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("stored timestamps must be timezone-aware")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        # SQLite hands back a naive value; it is UTC by construction of the bind
        # side, so re-attaching the zone restores the instant losslessly.
        # PostgreSQL hands back an aware one in the session's zone.
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


#: How long a writer waits for the lock before giving up, in milliseconds.
#:
#: Longer than pysqlite's five-second default: a request that collided with
#: another writer should wait for it rather than report a locked database to a
#: person who did nothing wrong.
BUSY_TIMEOUT_MS = 15_000


#: Execution option marking a transaction that will only ever read.
#:
#: A string key rather than a subclass or a second engine factory because that is
#: what SQLAlchemy already carries down to the connection the ``begin`` handler
#: is given, and the handler is the only place that can act on it.
READ_ONLY = "groundscribe_read_only"


def read_only(engine: Engine) -> Engine:
    """The same engine and the same pool, for transactions that only read.

    Reads get a *deferred* transaction, which under write-ahead logging is the
    difference between an application that answers while something is writing
    and one that does not: a deferred reader proceeds against the last committed
    snapshot, and an immediate one waits for a write lock it will never use.

    The promise is one-way and unenforced by SQLite: a transaction that takes
    this option and then writes gets the snapshot-upgrade refusal that
    ``BEGIN IMMEDIATE`` exists to avoid. That is the right failure — loud, at the
    write, in the code that broke the promise.
    """
    return engine.execution_options(**{READ_ONLY: True})


def _is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def _is_in_memory_sqlite(url: str) -> bool:
    return _is_sqlite(url) and (":memory:" in url or url.endswith("//"))


def _ensure_sqlite_directory(url: str) -> None:
    """SQLite creates the database file but not the directory it lives in.

    The file is made here, readable by its owner alone, rather than by SQLite with
    the process's umask: it holds every password hash and every saved key. SQLite
    gives the files it keeps beside it (``-wal``, ``-shm``) the same mode.
    """
    database = make_url(url).database
    if database:
        path = Path(database)
        path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))


def _without_row_values(context: ExceptionContext) -> DBAPIError | None:
    """Make a PostgreSQL error say what went wrong, without the values it went wrong on.

    ``hide_parameters`` keeps the values out of SQLAlchemy's own text, but the
    server's message carries them: ``DETAIL:  Key (login)=(...) already exists.``
    and ``Failing row contains (...)`` hold the row being written, and the
    message of a data exception quotes the value it could not read. That text
    reaches logs, job errors and the server's own error report, so it is cut
    here, once, for every statement, and no caller has to remember to.

    What is kept is the *primary* message, which names the constraint, table and
    column; the error class; and the SQLSTATE the code reads (see
    :func:`is_unique_violation`). The driver error is changed in place, because
    SQLAlchemy chains the exception it raises to that one, and a traceback prints
    its whole chain. The values stay reachable through the driver's ``diag``,
    which nothing here prints.

    SQLite's messages name a column and never a value, and a driver error with
    no server message (a refused connection) has nothing to cut, so both pass
    through untouched.
    """
    original = context.original_exception
    diagnostics: Any = getattr(original, "diag", None)
    primary = getattr(diagnostics, "message_primary", None)
    wrapper = context.sqlalchemy_exception
    if original is None or not isinstance(primary, str) or not isinstance(wrapper, DBAPIError):
        return None
    sqlstate = str(diagnostics.sqlstate)
    if sqlstate.startswith(_DATA_EXCEPTION_CLASS):
        primary = f"invalid data (SQLSTATE {sqlstate}); the value is not shown"
    original.args = (primary,)
    return type(wrapper)(
        wrapper.statement,
        wrapper.params,
        original,
        hide_parameters=True,
        connection_invalidated=wrapper.connection_invalidated,
        code=wrapper.code,
        ismulti=wrapper.ismulti,
    )


def create_engine(url: str = DEFAULT_URL) -> Engine:
    """Create a SQLAlchemy engine with sensible cross-provider defaults.

    In-memory SQLite gets a :class:`StaticPool` so every connection shares the
    same database (otherwise each connection would get its own empty one). For
    all SQLite engines we turn on ``PRAGMA foreign_keys`` so referential
    integrity is enforced exactly as it is on Postgres.
    """
    # An error does not quote the values the statement carried: a password hash, a
    # session's hash, an encrypted key, and what a person was writing. The message
    # is logged, stored on a job and printed by the server, none of which keep
    # values apart from the rows they belong in.
    kwargs: dict[str, Any] = {"future": True, "hide_parameters": True}
    if _is_sqlite(url):
        kwargs["connect_args"] = {"check_same_thread": False}
        if _is_in_memory_sqlite(url):
            kwargs["poolclass"] = StaticPool
        else:
            _ensure_sqlite_directory(url)

    engine = sa_create_engine(url, **kwargs)
    event.listen(engine, "handle_error", _without_row_values, retval=True)

    if _is_sqlite(url):
        _install_sqlite_transaction_control(engine, on_disk=not _is_in_memory_sqlite(url))

    return engine


def _install_sqlite_transaction_control(engine: Engine, *, on_disk: bool) -> None:
    """Make pysqlite behave like a normal transactional database.

    pysqlite (the stdlib sqlite3 driver) does not emit ``BEGIN`` and silently
    commits before DDL, which breaks nested-transaction / savepoint isolation —
    an outer ``ROLLBACK`` cannot undo data a ``RELEASE SAVEPOINT`` already
    committed. The documented fix is to take transaction control away from the
    driver (``isolation_level = None``) and emit ``BEGIN`` ourselves. We also
    enable ``PRAGMA foreign_keys`` so referential integrity matches Postgres.

    A database on disk additionally gets **write-ahead logging** and a busy
    timeout, because the local installation runs two processes against it: the
    API writes for the length of a command while the worker polls the queue.
    Under the rollback journal a commit locks the whole database and a
    reader arriving during one is refused rather than delayed, which is how
    running the pair surfaces as ``database is locked``. Both settings bring
    SQLite closer to what Postgres already does, so nothing above the engine has
    to know which it is talking to.

    The in-memory database gets neither: there is no file to write ahead into,
    and the single shared connection cannot contend with itself.
    """

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection: Any, _record: Any) -> None:
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        if on_disk:
            # Per connection, not once per engine: the journal mode is a property
            # of the database and persists, but the timeout is a property of the
            # connection and would otherwise be the driver's default on every
            # connection after the first.
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn: Any) -> None:
        # ``IMMEDIATE`` on disk, and this is the setting that makes two writing
        # processes work at all. A deferred transaction begins as a reader; a
        # reader that later writes must upgrade its snapshot, and if anything
        # committed in between SQLite refuses *immediately* — the one busy case
        # where the timeout is not consulted, because waiting cannot refresh a
        # stale snapshot. Every command reads before it writes, so under
        # contention with the worker that refusal would be the common case
        # rather than a rare one.
        #
        # A transaction that says it will only read gets ``BEGIN`` and proceeds
        # against the last committed snapshot, which is what write-ahead logging
        # is for.
        if not on_disk:
            conn.exec_driver_sql("BEGIN")
            return
        reading = bool(conn.get_execution_options().get(READ_ONLY, False))
        conn.exec_driver_sql("BEGIN" if reading else "BEGIN IMMEDIATE")


def serialise(session: Session, name: str) -> None:
    """Let one transaction at a time past this point, among those that name ``name``.

    For a rule about several rows ("at most one", "at least one"), which no row
    lock can hold: two transactions that each check and then write would both
    pass the check. Held until the transaction ends.

    PostgreSQL takes an advisory lock. SQLite needs nothing: a writing
    transaction there already holds the database's one write lock from its
    first statement (see ``BEGIN IMMEDIATE`` above).
    """
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext(:name))"), {"name": name})


def lock_row(session: Session, row: Base) -> None:
    """Take the row's lock, to serialise whoever else takes it, and read the row again.

    For a row that is only locked to make work on it run one at a time, never to
    protect its key. PostgreSQL then takes ``FOR NO KEY UPDATE``, which leaves
    rows that point at this one free to be written: a plain ``FOR UPDATE`` on a
    source and one on its project, taken in opposite orders by a replacement and
    by a check that writes a link, would each wait for the other's row (every
    row written with a foreign key takes a share of the row it points at).

    SQLite needs no row lock: a writing transaction there already holds the
    database's one write lock.

    A row that another transaction deleted since it was loaded is not there to lock:
    that is "not found", the answer for a row nobody has.
    """
    identity = inspect(row).identity
    assert identity is not None, "only a row that is stored can be locked"
    locked = session.get(
        type(row), identity, with_for_update={"key_share": True}, populate_existing=True
    )
    if locked is None:
        raise NotFound("It was deleted a moment ago.")


def is_unique_violation(error: IntegrityError) -> bool:
    """Whether ``error`` is a unique constraint refusing a second row.

    Read off the driver, because both databases report every broken constraint
    through one exception class.
    """
    origin = error.orig
    return getattr(origin, "sqlstate", None) == _UNIQUE_VIOLATION or (
        "UNIQUE constraint failed" in str(origin)
    )


#: What a database says when it is *held*, rather than broken.
#:
#: Matched on the driver's own words because both supported databases report
#: contention through the exception class they use for everything else. Treating
#: every ``OperationalError`` as contention would tell someone whose schema is
#: missing to try again, forever.
CONTENTION_MARKERS: tuple[str, ...] = (
    "database is locked",
    "database table is locked",
    "lock timeout",
    "deadlock detected",
)

#: What a person or a program is told of contention. Written here rather than taken from
#: the exception, whose message is a SQL statement and a link to driver documentation.
BUSY_DETAIL = "The database is busy. Nothing was changed; try again in a moment."


def is_contention(error: OperationalError) -> bool:
    """Whether ``error`` is the database being held by somebody else, which waiting cures."""
    origin = getattr(error, "orig", error)
    return any(marker in str(origin).lower() for marker in CONTENTION_MARKERS)


def session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured :class:`sessionmaker` bound to ``engine``."""
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


#: Opens one short unit of work: a session that commits on a clean exit, rolls
#: back on an error, and is closed either way.
#:
#: The shape long-running code is handed instead of a session. A job that held
#: one session for its whole life would hold SQLite's write lock for the length
#: of a model call; a job that asks for a transaction each time it has something
#: to write holds it for milliseconds.
TransactionFactory = Callable[[], AbstractContextManager[Session]]


@contextmanager
def transaction(factory: sessionmaker[Session]) -> Iterator[Session]:
    """One unit of work on a fresh session from ``factory``.

    Commits when the block exits cleanly and rolls back when it raises. Rows
    loaded inside stay readable afterwards (``expire_on_commit`` is off), which
    is what lets a caller carry a result out of the block without carrying the
    transaction out with it.
    """
    session = factory()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()
