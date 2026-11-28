"""Migrations: the baseline round-trips, and yields exactly the schema the models declare."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect

import groundscribe.domain.models
import groundscribe.jobs.models
import groundscribe.provenance.models  # noqa: F401
from groundscribe.db import Base

ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"


def _config(db_url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    cfg.set_main_option("sqlalchemy.url", db_url)
    return cfg


def _url(tmp_path: Path) -> str:
    return f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def test_there_is_exactly_one_baseline_revision() -> None:
    script = ScriptDirectory.from_config(_config("sqlite+pysqlite://"))
    assert [revision.revision for revision in script.walk_revisions()] == ["0001_baseline"]


def test_upgrade_then_downgrade_round_trips(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))

    command.upgrade(cfg, "head")
    assert _tables(engine) == set(Base.metadata.tables)

    command.downgrade(cfg, "base")
    assert _tables(engine) == set()
    engine.dispose()


def test_a_migrated_database_has_exactly_the_schema_the_models_declare(tmp_path: Path) -> None:
    """Autogenerate against a freshly migrated database must find nothing to do."""
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = create_engine(_url(tmp_path))

    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)
    engine.dispose()

    assert differences == []


def test_the_environment_names_the_database_when_the_config_does_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GROUNDSCRIBE_DATABASE_URL", _url(tmp_path))
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))

    command.upgrade(cfg, "head")

    engine = create_engine(_url(tmp_path))
    assert _tables(engine) == set(Base.metadata.tables)
    engine.dispose()
