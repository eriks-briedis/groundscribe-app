"""Shared fixtures: an in-memory schema, a rolled-back session, and file-backed pieces."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

# Importing the ORM modules registers their tables on ``Base.metadata``.
import groundscribe.domain.models
import groundscribe.jobs.models
import groundscribe.provenance.models  # noqa: F401
from groundscribe.db import Base, TransactionFactory, create_engine, transactions
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.snapshot_store import SnapshotStore


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """One in-memory engine with the full mapped schema, created once."""
    eng = create_engine()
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
    """A database on disk with the full schema: what two connections can contend over."""
    eng = create_engine(f"sqlite+pysqlite:///{tmp_path / 'groundscribe.db'}")
    Base.metadata.create_all(eng)
    try:
        yield eng
    finally:
        eng.dispose()


@pytest.fixture
def transaction(file_engine: Engine) -> TransactionFactory:
    """Short committed transactions against the on-disk database."""
    return transactions(file_engine)
