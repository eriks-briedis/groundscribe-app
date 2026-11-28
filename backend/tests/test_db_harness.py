"""The engine factory, the transaction helper, and the isolation the fixtures promise."""

from __future__ import annotations

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from groundscribe.db import Base, TransactionFactory, create_engine, session_factory
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot


def _snapshot(snapshot_id: str) -> ArtifactSnapshot:
    return ArtifactSnapshot(
        id=snapshot_id,
        artifact_type=ArtifactType.RAW_RESPONSE,
        content_hash="0" * 64,
        content_location="00/0",
        size=0,
    )


def test_engine_factory_round_trips_a_model() -> None:
    engine = create_engine()
    Base.metadata.create_all(engine)
    with session_factory(engine)() as session:
        session.add(_snapshot("s1"))
        session.commit()
        assert session.scalars(select(ArtifactSnapshot.id)).all() == ["s1"]
    engine.dispose()


def test_foreign_keys_are_enforced(db_session: Session) -> None:
    orphan = _snapshot("child")
    orphan.parent_snapshot_id = "no-such-parent"
    db_session.add(orphan)

    with pytest.raises(IntegrityError, match=r"(?i)foreign key"):
        db_session.flush()


def test_schema_is_created_for_the_fixture(engine: Engine) -> None:
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables)


def test_isolation_first_writer(db_session: Session) -> None:
    db_session.add(_snapshot("isolated"))
    db_session.flush()
    assert db_session.get(ArtifactSnapshot, "isolated") is not None


def test_isolation_second_writer(db_session: Session) -> None:
    assert db_session.get(ArtifactSnapshot, "isolated") is None


def test_a_transaction_commits_on_a_clean_exit(transaction: TransactionFactory) -> None:
    with transaction() as session:
        session.add(_snapshot("kept"))

    with transaction() as session:
        assert session.get(ArtifactSnapshot, "kept") is not None


def test_a_transaction_rolls_back_when_its_block_raises(transaction: TransactionFactory) -> None:
    with pytest.raises(RuntimeError), transaction() as session:
        session.add(_snapshot("lost"))
        session.flush()
        raise RuntimeError("changed my mind")

    with transaction() as session:
        assert session.get(ArtifactSnapshot, "lost") is None


def test_rows_stay_readable_after_their_transaction_ends(transaction: TransactionFactory) -> None:
    with transaction() as session:
        row = _snapshot("carried")
        session.add(row)

    assert row.id == "carried"
    assert row.artifact_type is ArtifactType.RAW_RESPONSE
