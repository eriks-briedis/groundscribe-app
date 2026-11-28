"""SQLite on disk, shared by two processes: who waits, and who never has to."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from groundscribe.db import BUSY_TIMEOUT_MS, create_engine, read_only


def pragma(engine: Engine, name: str) -> str:
    with engine.connect() as connection:
        return str(connection.exec_driver_sql(f"PRAGMA {name}").scalar())


@pytest.fixture
def file_url(tmp_path: Path) -> str:
    return f"sqlite+pysqlite:///{tmp_path / 'groundscribe.db'}"


def test_a_file_database_journals_ahead_of_itself(file_url: str) -> None:
    engine = create_engine(file_url)
    assert pragma(engine, "journal_mode").lower() == "wal"
    engine.dispose()


def test_a_second_writer_waits_rather_than_failing_immediately(file_url: str) -> None:
    engine = create_engine(file_url)
    assert int(pragma(engine, "busy_timeout")) == BUSY_TIMEOUT_MS
    engine.dispose()


def test_an_in_memory_database_is_left_alone() -> None:
    engine = create_engine("sqlite+pysqlite://")
    assert pragma(engine, "journal_mode").lower() == "memory"
    engine.dispose()


def test_a_transaction_that_reads_then_writes_is_not_refused(file_url: str) -> None:
    """Under a deferred ``BEGIN`` the second writer would be refused outright.

    Staged with two threads: one writes while the other is between its read and
    its write. Both must land, in whichever order the lock granted.
    """
    engine = create_engine(file_url)
    with engine.begin() as setup:
        setup.exec_driver_sql("CREATE TABLE t (id INTEGER PRIMARY KEY)")

    failures: list[Exception] = []
    reading = threading.Event()

    def other_process() -> None:
        reading.wait(timeout=5)
        try:
            with engine.begin() as connection:
                connection.exec_driver_sql("INSERT INTO t (id) VALUES (2)")
        except Exception as problem:
            failures.append(problem)

    other = threading.Thread(target=other_process)
    other.start()

    try:
        with engine.begin() as command:
            command.exec_driver_sql("SELECT count(*) FROM t")
            reading.set()
            # Long enough for the other side to get in between the read and the write.
            time.sleep(0.3)
            command.exec_driver_sql("INSERT INTO t (id) VALUES (1)")
    except Exception as problem:
        failures.append(problem)

    other.join(timeout=30)
    with engine.connect() as reader:
        rows = reader.exec_driver_sql("SELECT count(*) FROM t").scalar()
    engine.dispose()

    assert failures == []
    assert rows == 2


def test_a_read_is_not_held_up_by_an_open_write(
    file_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Shortened because the failure mode is *waiting*: a broken build would
    # otherwise look like a hung suite.
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    engine = create_engine(file_url)
    with engine.begin() as setup:
        setup.exec_driver_sql("CREATE TABLE note (id INTEGER PRIMARY KEY, body TEXT)")
        setup.exec_driver_sql("INSERT INTO note (id, body) VALUES (1, 'committed')")

    writer = engine.connect()
    writer.begin()
    writer.exec_driver_sql("INSERT INTO note (id, body) VALUES (2, 'uncommitted')")

    try:
        with read_only(engine).connect() as reader:
            visible = reader.exec_driver_sql("SELECT body FROM note ORDER BY id").scalars().all()
    finally:
        writer.rollback()
        writer.close()
        engine.dispose()

    assert visible == ["committed"]


def test_a_read_only_connection_that_writes_anyway_is_refused(
    file_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    engine = create_engine(file_url)
    with engine.begin() as setup:
        setup.exec_driver_sql("CREATE TABLE note (id INTEGER PRIMARY KEY)")

    holder = engine.connect()
    holder.begin()
    holder.exec_driver_sql("INSERT INTO note (id) VALUES (1)")

    try:
        with pytest.raises(OperationalError), read_only(engine).begin() as pretending:
            pretending.exec_driver_sql("INSERT INTO note (id) VALUES (2)")
    finally:
        holder.rollback()
        holder.close()
        engine.dispose()


def test_the_configuration_survives_a_second_connection(file_url: str) -> None:
    """``busy_timeout`` is per connection, so every connection must be given it."""
    engine = create_engine(file_url)

    with engine.connect() as first:
        first_timeout = first.exec_driver_sql("PRAGMA busy_timeout").scalar()
    with engine.connect() as second:
        second_timeout = second.exec_driver_sql("PRAGMA busy_timeout").scalar()

    assert first_timeout == second_timeout == BUSY_TIMEOUT_MS
    engine.dispose()
