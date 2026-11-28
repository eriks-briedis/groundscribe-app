"""Engine creation prepares what SQLite will not create for itself."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

from groundscribe.db import create_engine


def test_a_sqlite_database_is_created_in_a_directory_that_does_not_exist_yet(
    tmp_path: Path,
) -> None:
    database = tmp_path / "data" / "nested" / "groundscribe.db"

    engine = create_engine(f"sqlite+pysqlite:///{database}")
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT 1")).scalar_one() == 1
    finally:
        engine.dispose()

    assert database.exists()
