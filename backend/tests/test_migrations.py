"""Migrations: they round-trip, keep existing rows, and yield exactly the mapped schema."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

import groundscribe.accounts.models
import groundscribe.db
import groundscribe.domain.models
import groundscribe.jobs.models
import groundscribe.provenance.models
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


def test_the_revisions_form_one_line_from_the_baseline() -> None:
    script = ScriptDirectory.from_config(_config("sqlite+pysqlite://"))
    assert [revision.revision for revision in script.walk_revisions()] == [
        "0002_accounts",
        "0001_baseline",
    ]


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


def test_adding_accounts_keeps_existing_rows_and_clears_owners_that_named_nobody(
    tmp_path: Path,
) -> None:
    """Rows written before there were users must survive their owner becoming a foreign key."""
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0001_baseline")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, status, user_id, dedupe_key, payload, result, "
                "attempts, max_attempts, created_at) VALUES ('j1', 'check', 'succeeded', "
                "'someone', 'j1', '{}', '{}', 1, 1, '2026-01-02 03:04:05')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO job_events (id, job_id, sequence, type, payload, created_at) "
                "VALUES ('e1', 'j1', 0, 'progress', '{}', '2026-01-02 03:04:05')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO operations (id, kind, user_id, status, started_at) VALUES "
                "('o1', 'check', 'someone', 'succeeded', '2026-01-02 03:04:05')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO model_invocations (id, operation_id, attempt_ordinal, outcome, "
                "api_type, model, template_id, template_version, input_tokens, output_tokens, "
                "started_at) VALUES ('m1', 'o1', 1, 'accepted', 'fake', 'fake-1', 't', 'v1', "
                "0, 0, '2026-01-02 03:04:05')"
            )
        )

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, user_id FROM jobs")).all() == [("j1", None)]
        assert connection.execute(text("SELECT id, user_id FROM operations")).all() == [
            ("o1", None)
        ]
        assert connection.execute(text("SELECT job_id FROM job_events")).scalar() == "j1"
        assert connection.execute(text("SELECT operation_id FROM model_invocations")).scalar() == (
            "o1"
        )
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_a_migrated_database_refuses_an_owner_who_is_not_a_user(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO jobs (id, kind, status, user_id, dedupe_key, payload, result, "
                "attempts, max_attempts, created_at) VALUES ('j1', 'check', 'pending', "
                "'nobody', 'j1', '{}', '{}', 0, 1, '2026-01-02 03:04:05')"
            )
        )
    engine.dispose()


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
