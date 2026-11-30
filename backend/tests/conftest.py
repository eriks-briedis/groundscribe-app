"""Shared fixtures: a schema, a rolled-back session, file-backed pieces, and a served app.

The database is SQLite unless ``GROUNDSCRIBE_TEST_DATABASE_URL`` names another
one, in which case every engine fixture uses that database instead.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

# Importing the ORM modules registers their tables on ``Base.metadata``.
import groundscribe.accounts.models
import groundscribe.claims.models
import groundscribe.comments.models
import groundscribe.connections.models
import groundscribe.domain.models
import groundscribe.importing.models
import groundscribe.jobs.models
import groundscribe.projects.models
import groundscribe.provenance.models
import groundscribe.reviewing.models
import groundscribe.sources.models  # noqa: F401
from account_helpers import WRITER_TWO_PASSWORD, Browser, SteppedClock, enrol, make_runtime
from checking_helpers import serve
from connection_helpers import Clients
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.key_access import require_access_key
from groundscribe.api.routes.connections import get_client_builder
from groundscribe.app.runtime import Runtime
from groundscribe.db import Base, TransactionFactory, create_engine
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.observability.logging import LOGGER_ROOT
from groundscribe.paths import prompts_root
from groundscribe.prompts import PromptStore
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.snapshot_store import SnapshotStore
from job_helpers import transactions
from log_helpers import Captured
from mcp_helpers import Agent, make_key, serving
from secret_scan import ACCOUNT_PASSWORD, Evidence, Scene
from streaming_helpers import StreamingClient

TEST_DATABASE_URL_ENV = "GROUNDSCRIBE_TEST_DATABASE_URL"


def _external_database_url() -> str | None:
    return os.environ.get(TEST_DATABASE_URL_ENV, "").strip() or None


def _delete_every_row(engine: Engine) -> None:
    with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            # In one statement, because projects and revisions refer to each other
            # and no order of row-by-row deletes satisfies both foreign keys.
            names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
            connection.execute(text(f"TRUNCATE TABLE {names} CASCADE"))
            return
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture(scope="session")
def external_database_url() -> str | None:
    """The external test database, with exactly the mapped schema and no rows.

    Rebuilt once per run: tables left by an earlier run may have another shape.
    """
    url = _external_database_url()
    if url is not None:
        eng = create_engine(url)
        Base.metadata.drop_all(eng)
        Base.metadata.create_all(eng)
        eng.dispose()
    return url


@pytest.fixture
def sqlite_only() -> None:
    """Skips a test of SQLite's own behaviour when the suite runs on another database."""
    if _external_database_url() is not None:
        pytest.skip("tests SQLite's own behaviour")


@pytest.fixture
def postgres_only() -> None:
    """Skips a test of PostgreSQL's own behaviour when the suite runs on SQLite."""
    url = _external_database_url()
    if url is None or make_url(url).get_backend_name() != "postgresql":
        pytest.skip("tests PostgreSQL's own behaviour")


@pytest.fixture(scope="session")
def engine(external_database_url: str | None) -> Iterator[Engine]:
    """One engine with the full mapped schema, created once. In memory by default."""
    eng = create_engine(external_database_url or "sqlite+pysqlite:///:memory:")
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
def file_engine(tmp_path: Path, external_database_url: str | None) -> Iterator[Engine]:
    """A database with the full schema that several connections can commit to.

    A file of the test's own by default. An external database is shared, so
    there the test's rows are deleted afterwards instead.
    """
    external = external_database_url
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
def check_runtime(runtime: Runtime) -> Runtime:
    """The runtime with the application's own prompt templates, which a check renders."""
    return replace(runtime, prompts=PromptStore(prompts_root()))


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> FakeLLMClient:
    """A scripted model: every saved connection is called through this client, and no endpoint."""
    client = FakeLLMClient()
    serve(monkeypatch, client)
    return client


@pytest.fixture
def drafter(monkeypatch: pytest.MonkeyPatch) -> StreamingClient:
    """A scripted model that streams: every saved connection is called through it."""
    client = StreamingClient()
    serve(monkeypatch, client)
    return client


@pytest.fixture
def app(runtime: Runtime) -> FastAPI:
    """The application as it is served: every path behind the access check."""
    return create_app(
        runtime_factory=lambda: runtime,
        access_check=require_session,
        key_check=require_access_key,
    )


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
def writer2(admin: Browser, new_browser: Callable[..., Browser]) -> Browser:
    """A browser signed in as a second ordinary user, ``writer2``."""
    signed_in = new_browser()
    enrol(
        admin, signed_in, login="writer2", display_name="Writer Two", password=WRITER_TWO_PASSWORD
    )
    return signed_in


@pytest.fixture
def serving_browser(new_browser: Callable[..., Browser]) -> Iterator[Browser]:
    """A signed-out browser whose application is running its lifespan, so that ``/mcp`` answers."""
    with serving(new_browser()) as running:
        yield running


@pytest.fixture
def agent(writer: Browser, serving_browser: Browser) -> Agent:
    """A program holding an access key of ``writer``."""
    return Agent(serving_browser, make_key(writer))


@pytest.fixture
def agent2(writer2: Browser, serving_browser: Browser) -> Agent:
    """A program holding an access key of ``writer2``, on the same server."""
    return Agent(serving_browser, make_key(writer2))


@pytest.fixture
def clients(app: FastAPI) -> Clients:
    """The client builder connection tests run through: a working endpoint until changed."""
    built = Clients()
    app.dependency_overrides[get_client_builder] = lambda: built
    return built


@pytest.fixture
def logged_everywhere() -> Iterator[Captured]:
    """Every record any logger produces during the test, at every level, the libraries' included."""
    handler = Captured()
    # The test's own browsers log each request they make, tokens in the path included;
    # no server does that, so they are not what is being looked at.
    handler.addFilter(lambda record: "http://testserver" not in record.getMessage())
    root = logging.getLogger()
    ours = logging.getLogger(LOGGER_ROOT)
    levels = (root.level, ours.level)
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    ours.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(levels[0])
        ours.setLevel(levels[1])


@pytest.fixture
def evidence(runtime: Runtime, logged_everywhere: Captured, tmp_path: Path) -> Evidence:
    """Where a scenario's secrets are looked for afterwards."""
    return Evidence(runtime=runtime, captured=logged_everywhere, root=tmp_path)


@pytest.fixture
def scene(evidence: Evidence, new_browser: Callable[..., Browser]) -> Scene:
    """An installation whose accounts have the planted password, every browser of it watched."""
    admin = evidence.browse(new_browser())
    admin.setup_admin(password=ACCOUNT_PASSWORD)
    writer = evidence.browse(new_browser())
    enrol(admin, writer, password=ACCOUNT_PASSWORD)
    return Scene(evidence, admin, writer)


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
