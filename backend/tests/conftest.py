"""Shared fixtures: a schema, a rolled-back session, file-backed pieces, and a served app.

The database is SQLite unless ``GROUNDSCRIBE_TEST_DATABASE_URL`` names another
one, in which case every engine fixture uses that database instead.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

# Importing the ORM modules registers their tables on ``Base.metadata``.
import groundscribe.accounts.models
import groundscribe.domain.models
import groundscribe.jobs.models
import groundscribe.projects.models
import groundscribe.provenance.models  # noqa: F401
from account_helpers import Browser, SteppedClock, enrol, make_runtime
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.app.runtime import Runtime
from groundscribe.db import Base, TransactionFactory, create_engine, transactions
from groundscribe.observability.logging import LOGGER_ROOT
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.snapshot_store import SnapshotStore
from log_helpers import Captured

TEST_DATABASE_URL_ENV = "GROUNDSCRIBE_TEST_DATABASE_URL"


def _external_database_url() -> str | None:
    return os.environ.get(TEST_DATABASE_URL_ENV, "").strip() or None


def _delete_every_row(engine: Engine) -> None:
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """One engine with the full mapped schema, created once. In memory by default."""
    eng = create_engine(_external_database_url() or "sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    """A session bound to an outer transaction that is rolled back after the test."""
    connection = engine.connect()
    outer = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        connection.close()


@pytest.fixture
def blob_store(tmp_path: Path) -> BlobStore:
    """A content-addressed blob store rooted in this test's temporary directory."""
    return BlobStore(tmp_path / "blobs")


@pytest.fixture
def snapshot_store(db_session: Session, blob_store: BlobStore) -> SnapshotStore:
    return SnapshotStore(db_session, blob_store)


@pytest.fixture
def file_engine(tmp_path: Path) -> Iterator[Engine]:
    """A database with the full schema that several connections can commit to.

    A file of the test's own by default. An external database is shared, so
    there the test's rows are deleted afterwards instead.
    """
    external = _external_database_url()
    eng = create_engine(external or f"sqlite+pysqlite:///{tmp_path / 'groundscribe.db'}")
    Base.metadata.create_all(eng)
    try:
        yield eng
    finally:
        if external:
            _delete_every_row(eng)
        eng.dispose()


@pytest.fixture
def transaction(file_engine: Engine) -> TransactionFactory:
    """Short committed transactions against the on-disk database."""
    return transactions(file_engine)


@pytest.fixture
def clock() -> SteppedClock:
    return SteppedClock()


@pytest.fixture
def runtime(file_engine: Engine, tmp_path: Path, clock: SteppedClock) -> Runtime:
    """A runtime on the test's database, with a clock the test moves."""
    return make_runtime(file_engine, tmp_path, clock=clock)


@pytest.fixture
def app(runtime: Runtime) -> FastAPI:
    """The application as it is served: every path behind the access check."""
    return create_app(runtime_factory=lambda: runtime, access_check=require_session)


@pytest.fixture
def new_browser(app: FastAPI) -> Callable[..., Browser]:
    """Opens another browser on the same application: separate cookies."""
    return lambda **options: Browser(app, **options)


@pytest.fixture
def browser(new_browser: Callable[..., Browser]) -> Browser:
    """A browser nobody has signed in with."""
    return new_browser()


@pytest.fixture
def admin(new_browser: Callable[..., Browser]) -> Browser:
    """A browser signed in as the installation's first administrator."""
    signed_in = new_browser()
    signed_in.setup_admin()
    return signed_in


@pytest.fixture
def writer(admin: Browser, new_browser: Callable[..., Browser]) -> Browser:
    """A browser signed in as an ordinary user, ``writer``."""
    signed_in = new_browser()
    enrol(admin, signed_in)
    return signed_in


@pytest.fixture
def captured() -> Iterator[Captured]:
    """Every record the application logs during the test."""
    handler = Captured()
    logger = logging.getLogger(LOGGER_ROOT)
    previous = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)
        logger.setLevel(previous)
