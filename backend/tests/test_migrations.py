"""Migrations: they round-trip, keep existing rows, and yield exactly the mapped schema."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

import groundscribe.accounts.models
import groundscribe.claims.models
import groundscribe.comments.models
import groundscribe.connections.models
import groundscribe.db
import groundscribe.domain.models
import groundscribe.importing.models
import groundscribe.jobs.models
import groundscribe.projects.models
import groundscribe.provenance.models
import groundscribe.reviewing.models
import groundscribe.sources.models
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
        "0014_articles",
        "0013_review_rounds",
        "0012_operation_job",
        "0011_editorial_review",
        "0010_mcp_import",
        "0009_article_notes",
        "0008_comments",
        "0007_cited_quote",
        "0006_claims",
        "0005_model_connections",
        "0004_sources",
        "0003_projects",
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


CONNECTION_TABLES = {"model_connections", "connection_tests"}
CLAIM_TABLES = {"claims", "claim_evidence", "claim_events"}
COMMENT_TABLES = {"comments", "edit_proposals", "edit_proposal_comments"}
MCP_TABLES = {"access_keys", "staged_uploads", "staged_imports"}
REVIEW_TABLES = {"reviews", "review_notes"}
ARTICLE_TABLES = {"articles"}

_AT = "'2026-01-02 03:04:05'"


def _insert_user(connection: Connection, user_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO users (id, login, display_name, role, created_at) "
            f"VALUES ('{user_id}', '{user_id}', '{user_id}', 'user', {_AT})"
        )
    )


def _insert_job(connection: Connection, job_id: str, project_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO jobs (id, kind, status, user_id, project_id, dedupe_key, payload, "
            f"result, attempts, max_attempts, created_at) VALUES ('{job_id}', 'check', "
            f"'succeeded', 'writer', '{project_id}', '{job_id}', '{{}}', '{{}}', 1, 1, {_AT})"
        )
    )


def _insert_operation(connection: Connection, operation_id: str, project_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO operations (id, kind, user_id, project_id, status, started_at) VALUES "
            f"('{operation_id}', 'check', 'writer', '{project_id}', 'succeeded', {_AT})"
        )
    )


def _owner(connection: Connection) -> str:
    """What the rows of an article name their owner by: from 0014 on, the article, and before
    it the project, which was the article."""
    return "article_id" if "articles" in inspect(connection).get_table_names() else "project_id"


def _insert_project_with_a_revision(connection: Connection, project_id: str) -> None:
    """A project and its one revision. From 0014 on the revision is its article's, an article
    of the project's own id."""
    if _owner(connection) == "article_id":
        _insert_project_with_an_article(connection, project_id)
        return
    connection.execute(
        text(
            "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at, "
            f"document_etag) VALUES ('{project_id}', 'writer', 'Article', 0, "
            f"{_AT}, {_AT}, 'etag')"
        )
    )
    connection.execute(
        text(
            "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, content_hash, "
            f"content_location, size) VALUES ('s-{project_id}', 1, 'document', 'h', 'h', 1)"
        )
    )
    connection.execute(
        text(
            "INSERT INTO revisions (id, project_id, ordinal, snapshot_id, kind, word_count, "
            f"created_at, updated_at) VALUES ('r-{project_id}', '{project_id}', 1, "
            f"'s-{project_id}', 'created', 0, {_AT}, {_AT})"
        )
    )
    connection.execute(
        text(f"UPDATE projects SET head_revision_id = 'r-{project_id}' WHERE id = '{project_id}'")
    )


def _insert_project_with_an_article(connection: Connection, project_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at) "
            f"VALUES ('{project_id}', 'writer', 'Project', 0, {_AT}, {_AT})"
        )
    )
    connection.execute(
        text(
            "INSERT INTO articles (id, project_id, title, title_is_custom, created_at, "
            f"updated_at, document_etag) VALUES ('{project_id}', '{project_id}', 'Article', 0, "
            f"{_AT}, {_AT}, 'etag')"
        )
    )
    connection.execute(
        text(
            "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, content_hash, "
            f"content_location, size) VALUES ('s-{project_id}', 1, 'document', 'h', 'h', 1)"
        )
    )
    connection.execute(
        text(
            "INSERT INTO revisions (id, article_id, ordinal, snapshot_id, kind, word_count, "
            f"created_at, updated_at) VALUES ('r-{project_id}', '{project_id}', 1, "
            f"'s-{project_id}', 'created', 0, {_AT}, {_AT})"
        )
    )
    connection.execute(
        text(f"UPDATE articles SET head_revision_id = 'r-{project_id}' WHERE id = '{project_id}'")
    )


def test_adding_projects_keeps_existing_rows_and_clears_projects_that_named_nothing(
    tmp_path: Path,
) -> None:
    """A database in use at 0002 holds jobs and operations whose project is only a string."""
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0002_accounts")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_job(connection, "j1", "project-1")
        _insert_operation(connection, "o1", "project-1")
        connection.execute(
            text(
                "INSERT INTO sessions (id, user_id, token_hash, created_at, last_seen_at, "
                f"expires_at, user_agent, label) VALUES ('s1', 'writer', 'h', {_AT}, {_AT}, "
                f"{_AT}, 'agent', 'label')"
            )
        )

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, user_id, project_id FROM jobs")).all() == [
            ("j1", "writer", None)
        ]
        assert connection.execute(text("SELECT id, user_id, project_id FROM operations")).all() == [
            ("o1", "writer", None)
        ]
        assert connection.execute(text("SELECT user_id FROM sessions")).scalar() == "writer"
        assert connection.execute(text("SELECT count(*) FROM projects")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_a_migrated_database_refuses_a_job_for_a_project_that_does_not_exist(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")

    for insert in (_insert_job, _insert_operation):
        with pytest.raises(IntegrityError), engine.begin() as connection:
            insert(connection, "x1", "no-such-project")
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_its_revisions_and_releases_the_rest(
    tmp_path: Path,
) -> None:
    """The cascade is the migration's to declare, not only the mapped classes'."""
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project_id in ("doomed", "kept"):
            _insert_project_with_a_revision(connection, project_id)
        _insert_job(connection, "j1", "doomed")
        _insert_operation(connection, "o1", "doomed")

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM revisions")).scalars().all() == ["r-kept"]
        assert connection.execute(text("SELECT project_id FROM jobs")).scalars().all() == [None]
        assert connection.execute(text("SELECT project_id FROM operations")).scalars().all() == [
            None
        ]
    engine.dispose()


def test_a_migrated_database_numbers_a_projects_revisions_once_each(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO revisions (id, article_id, ordinal, snapshot_id, kind, word_count, "
                f"created_at, updated_at) VALUES ('r2', 'p1', 1, 's-p1', 'autosave', 0, {_AT}, "
                f"{_AT})"
            )
        )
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


def _insert_source_with_a_segment(connection: Connection, project_id: str) -> None:
    """A source with one revision and one segment, in a project made by the helper above."""
    connection.execute(
        text(
            "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, content_hash, "
            f"content_location, size) VALUES ('o-{project_id}', 1, 'source_original', 'h', 'h', 1)"
        )
    )
    connection.execute(
        text(
            "INSERT INTO sources (id, project_id, name, media_type, role, created_at, updated_at) "
            f"VALUES ('src-{project_id}', '{project_id}', 'eval-run-notes.md', 'text/markdown', "
            f"'source', {_AT}, {_AT})"
        )
    )
    connection.execute(
        text(
            "INSERT INTO source_revisions (id, source_id, ordinal, file_name, "
            "original_snapshot_id, size_bytes, content_hash, status, locator_kind, "
            "segment_count, char_count, created_at) "
            f"VALUES ('rev-{project_id}', 'src-{project_id}', 1, 'eval-run-notes.md', "
            f"'o-{project_id}', 1, 'h', 'ready', 'line', 1, 1, {_AT})"
        )
    )
    connection.execute(
        text(
            f"UPDATE sources SET current_revision_id = 'rev-{project_id}' "
            f"WHERE id = 'src-{project_id}'"
        )
    )
    connection.execute(
        text(
            "INSERT INTO source_segments (id, revision_id, ordinal, kind, text, text_hash, "
            f"char_start, char_end, locator) VALUES ('seg-{project_id}', 'rev-{project_id}', 0, "
            "'paragraph', 'x', 'h', 0, 1, '{\"line_start\": 1, \"line_end\": 1}')"
        )
    )


def test_adding_sources_keeps_the_projects_and_jobs_of_a_database_in_use(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0003_projects")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_job(connection, "j1", "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, head_revision_id FROM articles")).all() == [
            ("p1", "r-p1")
        ]
        assert connection.execute(text("SELECT project_id FROM jobs")).scalars().all() == ["p1"]
        for table in ("sources", "source_revisions", "source_segments"):
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_the_sources_and_keeps_the_projects(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    command.downgrade(cfg, "0003_projects")

    assert _tables(engine) == {
        name
        for name in Base.metadata.tables
        if not name.startswith("source")
        and name
        not in CONNECTION_TABLES
        | CLAIM_TABLES
        | COMMENT_TABLES
        | MCP_TABLES
        | REVIEW_TABLES
        | ARTICLE_TABLES
    }
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM projects")).scalars().all() == ["p1"]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_its_sources_revisions_and_segments(
    tmp_path: Path,
) -> None:
    """The cascades are the migration's to declare, not only the mapped classes'."""
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project_id in ("doomed", "kept"):
            _insert_project_with_a_revision(connection, project_id)
            _insert_source_with_a_segment(connection, project_id)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-kept"]
        assert connection.execute(text("SELECT id FROM source_revisions")).scalars().all() == [
            "rev-kept"
        ]
        assert connection.execute(text("SELECT id FROM source_segments")).scalars().all() == [
            "seg-kept"
        ]
    engine.dispose()


def test_a_migrated_database_numbers_revisions_and_segments_once_each(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO source_revisions (id, source_id, ordinal, file_name, "
                "original_snapshot_id, size_bytes, content_hash, status, locator_kind, "
                "segment_count, char_count, created_at) VALUES ('rev2', 'src-p1', 1, 'f', 'o-p1', "
                f"1, 'h', 'ready', 'line', 0, 0, {_AT})"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO source_segments (id, revision_id, ordinal, kind, text, text_hash, "
                "char_start, char_end, locator) VALUES ('seg2', 'rev-p1', 0, 'paragraph', 'x', "
                "'h', 0, 1, '{}')"
            )
        )
    engine.dispose()


def test_a_migrated_database_refuses_sources_that_belong_to_nothing(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))

    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO sources (id, project_id, name, media_type, role, created_at, "
                f"updated_at) VALUES ('s1', 'no-such-project', 'n', 'text/plain', 'source', {_AT}, "
                f"{_AT})"
            )
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO source_segments (id, revision_id, ordinal, kind, text, text_hash, "
                "char_start, char_end, locator) VALUES ('seg1', 'no-such-revision', 0, "
                "'paragraph', 'x', 'h', 0, 1, '{}')"
            )
        )
    engine.dispose()


def _insert_connection(connection: Connection, connection_id: str, user_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO model_connections (id, user_id, name, api_type, base_url, model, "
            f"created_at, updated_at) VALUES ('{connection_id}', '{user_id}', 'Mine', "
            f"'openai_compatible', 'https://api.example.com/v1', 'example-model', {_AT}, {_AT})"
        )
    )


def test_adding_connections_keeps_the_users_and_sources_of_a_database_in_use(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0004_sources")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM users")).scalars().all() == ["writer"]
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-p1"]
        for table in ("model_connections", "connection_tests"):
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_the_connections_and_keeps_the_sources(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")
        _insert_connection(connection, "c1", "writer")

    command.downgrade(cfg, "0004_sources")

    assert (
        _tables(engine)
        == set(Base.metadata.tables)
        - CONNECTION_TABLES
        - CLAIM_TABLES
        - COMMENT_TABLES
        - MCP_TABLES
        - REVIEW_TABLES
        - ARTICLE_TABLES
    )
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-p1"]
    engine.dispose()


def test_a_migrated_database_holds_one_connection_per_user(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_user(connection, "writer2")
        _insert_connection(connection, "c1", "writer")
        _insert_connection(connection, "c2", "writer2")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_connection(connection, "c3", "writer")
    engine.dispose()


def test_a_migrated_database_refuses_connections_and_tests_that_belong_to_nobody(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_connection(connection, "c1", "nobody")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO connection_tests (id, user_id, fingerprint, report, created_at) "
                f"VALUES ('t1', 'nobody', 'f', '{{}}', {_AT})"
            )
        )
    engine.dispose()


def _insert_claim(connection: Connection, claim_id: str, project_id: str) -> None:
    connection.execute(
        text(
            f"INSERT INTO claims (id, {_owner(connection)}, text, text_hash, state, kind, origin, "
            f"attached, created_at, updated_at) VALUES ('{claim_id}', '{project_id}', "
            f"'6 of 10 tests passed', 'h', 'unchecked', 'unknown', 'author', 1, {_AT}, {_AT})"
        )
    )


def _insert_evidence(connection: Connection, claim_id: str, project_id: str) -> None:
    connection.execute(
        text(
            "INSERT INTO claim_evidence (id, claim_id, source_id, source_revision_ordinal, "
            "segment_ordinal, stance, attached_by, stale, created_at) "
            f"VALUES ('ev-{claim_id}', '{claim_id}', 'src-{project_id}', 1, 0, 'cited', "
            f"'author', 0, {_AT})"
        )
    )


def _insert_event(connection: Connection, claim_id: str, sequence: int) -> None:
    connection.execute(
        text(
            "INSERT INTO claim_events (id, claim_id, sequence, kind, actor, summary, created_at) "
            f"VALUES ('evt-{claim_id}-{sequence}', '{claim_id}', {sequence}, 'created', "
            f"'author', 'Marked as a claim.', {_AT})"
        )
    )


def _project_with_a_claim(connection: Connection, project_id: str) -> None:
    _insert_project_with_a_revision(connection, project_id)
    _insert_source_with_a_segment(connection, project_id)
    claim_id = f"claim-{project_id}"
    _insert_claim(connection, claim_id, project_id)
    _insert_evidence(connection, claim_id, project_id)
    _insert_event(connection, claim_id, 1)


def test_adding_claims_keeps_the_projects_and_sources_of_a_database_in_use(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0005_model_connections")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-p1"]
        for table in CLAIM_TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_the_claims_and_keeps_the_sources(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_claim(connection, "p1")

    command.downgrade(cfg, "0005_model_connections")

    assert _tables(engine) == (
        set(Base.metadata.tables)
        - CLAIM_TABLES
        - COMMENT_TABLES
        - MCP_TABLES
        - REVIEW_TABLES
        - ARTICLE_TABLES
    )
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-p1"]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_its_claims_evidence_and_events(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project_id in ("doomed", "kept"):
            _project_with_a_claim(connection, project_id)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM claims")).scalars().all() == ["claim-kept"]
        assert connection.execute(text("SELECT id FROM claim_evidence")).scalars().all() == [
            "ev-claim-kept"
        ]
        assert connection.execute(text("SELECT id FROM claim_events")).scalars().all() == [
            "evt-claim-kept-1"
        ]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_source_takes_the_evidence_linked_to_it(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_claim(connection, "p1")

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM sources WHERE id = 'src-p1'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM claim_evidence")).scalar() == 0
        assert connection.execute(text("SELECT id FROM claims")).scalars().all() == ["claim-p1"]
    engine.dispose()


def test_a_migrated_database_numbers_the_events_of_a_claim_once_each(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_claim(connection, "p1")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_event(connection, "claim-p1", 1)
    engine.dispose()


def test_a_migrated_database_refuses_claims_evidence_and_events_that_belong_to_nothing(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_claim(connection, "orphan", "no-such-project")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_evidence(connection, "no-such-claim", "p1")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_event(connection, "no-such-claim", 1)
    engine.dispose()


def test_adding_the_writers_quote_keeps_the_evidence_of_a_database_in_use(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0006_claims")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")
        connection.execute(
            text(
                "INSERT INTO claims (id, project_id, text, text_hash, state, kind, origin, "
                "attached, created_at, updated_at) VALUES ('c1', 'p1', 'Six passed', 'h', "
                f"'unchecked', 'unknown', 'author', 1, {_AT}, {_AT})"
            )
        )
        connection.execute(
            text(
                "INSERT INTO claim_evidence (id, claim_id, source_id, source_revision_ordinal, "
                "segment_ordinal, quote, stance, attached_by, stale, created_at) VALUES "
                f"('e1', 'c1', 'src-p1', 1, 0, 'Six passed', 'cited', 'author', 0, {_AT})"
            )
        )

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT id, quote, author_quote, stance FROM claim_evidence")
        ).all() == [("e1", "Six passed", None, "cited")]
    command.downgrade(cfg, "0006_claims")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, quote FROM claim_evidence")).all() == [
            ("e1", "Six passed")
        ]
    engine.dispose()


def _insert_comment(connection: Connection, comment_id: str, project_id: str) -> None:
    connection.execute(
        text(
            f"INSERT INTO comments ({_owner(connection)}, id, body, quote, status, created_at, "
            f"updated_at) VALUES ('{project_id}', '{comment_id}', 'Shorten this.', "
            "'A long sentence.', "
            f"'pending', {_AT}, {_AT})"
        )
    )


def _insert_proposal(connection: Connection, proposal_id: str, project_id: str) -> None:
    connection.execute(
        text(
            f"INSERT INTO edit_proposals (id, {_owner(connection)}, job_id, in_scope, target, "
            "original, "
            "replacement, unverified_figures, revision_ordinal, status, created_at) VALUES "
            f"('{proposal_id}', '{project_id}', 'job-1', 1, '{{}}', 'A long sentence.', 'Short.', "
            f"'[]', 1, 'pending', {_AT})"
        )
    )


def _insert_answer(
    connection: Connection, proposal_id: str, comment_id: str, project_id: str
) -> None:
    connection.execute(
        text(
            f"INSERT INTO edit_proposal_comments (proposal_id, comment_id, {_owner(connection)}) "
            f"VALUES ('{proposal_id}', '{comment_id}', '{project_id}')"
        )
    )


def _project_with_a_comment(connection: Connection, project_id: str) -> None:
    _insert_project_with_a_revision(connection, project_id)
    _insert_comment(connection, f"comment-{project_id}", project_id)
    _insert_proposal(connection, f"proposal-{project_id}", project_id)
    _insert_answer(connection, f"proposal-{project_id}", f"comment-{project_id}", project_id)


def test_adding_comments_keeps_the_projects_of_a_database_in_use(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0007_cited_quote")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM projects")).scalars().all() == ["p1"]
        for table in COMMENT_TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_the_comments_and_keeps_the_claims(tmp_path: Path) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_claim(connection, "p1")
        _project_with_a_comment(connection, "p2")

    command.downgrade(cfg, "0007_cited_quote")

    assert _tables(engine) == (
        set(Base.metadata.tables) - COMMENT_TABLES - MCP_TABLES - REVIEW_TABLES - ARTICLE_TABLES
    )
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM claims")).scalars().all() == ["claim-p1"]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_its_comments_and_proposals(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project_id in ("doomed", "kept"):
            _project_with_a_comment(connection, project_id)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM comments")).scalars().all() == [
            "comment-kept"
        ]
        assert connection.execute(text("SELECT id FROM edit_proposals")).scalars().all() == [
            "proposal-kept"
        ]
        assert connection.execute(text("SELECT proposal_id FROM edit_proposal_comments")).all() == [
            ("proposal-kept",)
        ]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_comment_or_a_proposal_takes_what_links_them(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_comment(connection, "p1")
        _insert_proposal(connection, "second", "p1")
        _insert_answer(connection, "second", "comment-p1", "p1")

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM edit_proposals WHERE id = 'second'"))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT proposal_id FROM edit_proposal_comments")).all() == [
            ("proposal-p1",)
        ]
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM comments WHERE id = 'comment-p1'"))
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM edit_proposal_comments")).scalar() == 0
        assert connection.execute(text("SELECT id FROM edit_proposals")).scalars().all() == [
            "proposal-p1"
        ]
    engine.dispose()


def test_a_migrated_database_keeps_comment_ids_apart_by_project(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_project_with_a_revision(connection, "p2")
        _insert_comment(connection, "same", "p1")
        _insert_comment(connection, "same", "p2")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_comment(connection, "same", "p1")
    engine.dispose()


def test_a_migrated_database_refuses_comments_and_proposals_that_belong_to_nothing(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_comment(connection, "p1")
        _insert_project_with_a_revision(connection, "p2")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_comment(connection, "orphan", "no-such-project")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_proposal(connection, "orphan", "no-such-project")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_answer(connection, "no-such-proposal", "comment-p1", "p1")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        # The comment is p1's, and the proposal says it is p2's.
        _insert_proposal(connection, "of-p2", "p2")
        _insert_answer(connection, "of-p2", "comment-p1", "p2")
    engine.dispose()


def test_adding_notes_on_the_whole_article_keeps_every_comment_as_a_comment_on_a_passage(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0008_comments")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_comment(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, scope, quote FROM comments")).all() == [
            ("comment-p1", "selection", "A long sentence.")
        ]
        assert connection.execute(text("SELECT count(*) FROM edit_proposal_comments")).scalar() == 1
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_a_migrated_database_says_a_comment_is_about_a_passage_unless_told_otherwise(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_comment(connection, "c1", "p1")
        connection.execute(
            text(
                "INSERT INTO comments (article_id, id, body, quote, scope, status, created_at, "
                f"updated_at) VALUES ('p1', 'c2', 'Open with the result.', '', 'article', "
                f"'pending', {_AT}, {_AT})"
            )
        )

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, scope FROM comments ORDER BY id")).all() == [
            ("c1", "selection"),
            ("c2", "article"),
        ]
    engine.dispose()


def test_downgrading_forgets_the_notes_on_the_whole_article_and_keeps_the_comments(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_comment(connection, "p1")
        connection.execute(
            text(
                "INSERT INTO comments (article_id, id, body, quote, scope, status, created_at, "
                f"updated_at) VALUES ('p1', 'note', 'Open with the result.', '', 'article', "
                f"'pending', {_AT}, {_AT})"
            )
        )

    command.downgrade(cfg, "0008_comments")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM comments")).scalars().all() == ["comment-p1"]
    assert "scope" not in {column["name"] for column in inspect(engine).get_columns("comments")}
    engine.dispose()


def test_the_migration_for_notes_on_the_whole_article_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: one added column, one delete, no
    table rebuilt."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    up, down = io.StringIO(), io.StringIO()
    cfg.output_buffer = up
    command.upgrade(cfg, "0008_comments:0009_article_notes", sql=True)
    cfg.output_buffer = down
    command.downgrade(cfg, "0009_article_notes:0008_comments", sql=True)

    assert (
        "ALTER TABLE comments ADD COLUMN scope VARCHAR(32) DEFAULT 'selection' NOT NULL;"
        in up.getvalue()
    )
    assert "CREATE TABLE" not in up.getvalue() + down.getvalue()
    assert "DELETE FROM comments WHERE scope = 'article';" in down.getvalue()
    assert "ALTER TABLE comments DROP COLUMN scope;" in down.getvalue()


def test_adding_access_keys_and_origins_keeps_the_sources_of_a_database_in_use(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0009_article_notes")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, name, origin FROM sources")).all() == [
            ("src-p1", "eval-run-notes.md", None)
        ]
        assert connection.execute(
            text("SELECT origin_revision, origin_author, origin_recorded_at FROM source_revisions")
        ).all() == [(None, None, None)]
        assert connection.execute(text("SELECT count(*) FROM source_segments")).scalar() == 1
        for table in MCP_TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_keys_and_staged_batches_and_the_origins_and_keeps_the_sources(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_source_with_a_segment(connection, "p1")
        connection.execute(text("UPDATE sources SET origin = 'docs/notes.md'"))
        connection.execute(
            text(
                "INSERT INTO access_keys (id, user_id, name, token_hash, prefix, created_at) "
                f"VALUES ('k1', 'writer', 'laptop', 'h', 'gsk_AbCd', {_AT})"
            )
        )
        connection.execute(
            text(
                "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, "
                "content_hash, content_location, size) VALUES ('staged', 1, 'staged_import', "
                "'h', 'h', 1)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO staged_uploads (id, user_id, file_name, snapshot_id, size_bytes, "
                f"content_hash, created_at, expires_at) VALUES ('up', 'writer', 'a.md', "
                f"'staged', 1, 'h', {_AT}, {_AT})"
            )
        )

    command.downgrade(cfg, "0009_article_notes")

    assert _tables(engine) == (
        set(Base.metadata.tables) - MCP_TABLES - REVIEW_TABLES - ARTICLE_TABLES
    )
    sources = {column["name"] for column in inspect(engine).get_columns("sources")}
    revisions = {column["name"] for column in inspect(engine).get_columns("source_revisions")}
    assert "origin" not in sources
    assert not {"origin_revision", "origin_author", "origin_recorded_at"} & revisions
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM sources")).scalars().all() == ["src-p1"]
        # The snapshots of what was staged go with it; the source's own stay.
        kept = connection.execute(text("SELECT id FROM artifact_snapshots")).scalars().all()
        assert "staged" not in kept and "o-p1" in kept
    engine.dispose()


def test_in_a_migrated_database_deleting_a_user_takes_their_keys_and_staged_data(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        for user in ("doomed", "kept"):
            _insert_user(connection, user)
            connection.execute(
                text(
                    "INSERT INTO access_keys (id, user_id, name, token_hash, prefix, created_at) "
                    f"VALUES ('key-{user}', '{user}', 'laptop', 'hash-{user}', 'gsk_AbCd', {_AT})"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, "
                    "content_hash, content_location, size) "
                    f"VALUES ('s-{user}', 1, 'staged_import', 'h', 'h', 1)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO staged_uploads (id, user_id, file_name, snapshot_id, size_bytes, "
                    f"content_hash, created_at, expires_at) VALUES ('up-{user}', '{user}', "
                    f"'a.md', 's-{user}', 1, 'h', {_AT}, {_AT})"
                )
            )

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM users WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM access_keys")).scalars().all() == [
            "key-kept"
        ]
        assert connection.execute(text("SELECT id FROM staged_uploads")).scalars().all() == [
            "up-kept"
        ]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_the_batches_staged_for_it(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project in ("doomed", "kept"):
            _insert_project_with_a_revision(connection, project)
            connection.execute(
                text(
                    "INSERT INTO staged_imports (id, user_id, project_id, items, staged_bytes, "
                    f"created_at, expires_at) VALUES ('batch-{project}', 'writer', '{project}', "
                    f"'[]', 0, {_AT}, {_AT})"
                )
            )

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM staged_imports")).scalars().all() == [
            "batch-kept"
        ]
    engine.dispose()


def test_a_migrated_database_refuses_a_key_twice_and_a_key_that_belongs_to_nobody(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        connection.execute(
            text(
                "INSERT INTO access_keys (id, user_id, name, token_hash, prefix, created_at) "
                f"VALUES ('k1', 'writer', 'laptop', 'same-hash', 'gsk_AbCd', {_AT})"
            )
        )

    for key_id, owner in (("k2", "writer"), ("k3", "nobody")):
        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO access_keys (id, user_id, name, token_hash, prefix, created_at) "
                    f"VALUES ('{key_id}', '{owner}', 'other', 'same-hash', 'gsk_AbCd', {_AT})"
                )
            )
    engine.dispose()


def test_the_migration_for_access_keys_and_origins_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: new tables and added columns, no rebuild."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    up, down = io.StringIO(), io.StringIO()
    cfg.output_buffer = up
    command.upgrade(cfg, "0009_article_notes:0010_mcp_import", sql=True)
    cfg.output_buffer = down
    command.downgrade(cfg, "0010_mcp_import:0009_article_notes", sql=True)

    written = up.getvalue()
    assert "CREATE TABLE access_keys (" in written
    assert "CONSTRAINT uq_access_keys_token_hash UNIQUE (token_hash)" in written
    assert "ON DELETE CASCADE" in written
    assert "last_used_at TIMESTAMP WITH TIME ZONE" in written
    assert "CREATE TABLE staged_uploads (" in written and "CREATE TABLE staged_imports (" in written
    assert "items JSON NOT NULL" in written
    assert "ALTER TABLE sources ADD COLUMN origin VARCHAR;" in written
    assert "ALTER TABLE source_revisions ADD COLUMN origin_revision VARCHAR;" in written
    assert "ALTER TABLE source_revisions ADD COLUMN origin_author VARCHAR;" in written
    assert (
        "ALTER TABLE source_revisions ADD COLUMN origin_recorded_at TIMESTAMP WITH TIME ZONE;"
        in written
    )
    assert "_alembic_tmp" not in written + down.getvalue()
    for table in ("access_keys", "staged_uploads", "staged_imports"):
        assert f"DROP TABLE {table};" in down.getvalue()
    assert "ALTER TABLE sources DROP COLUMN origin;" in down.getvalue()
    assert (
        "DELETE FROM artifact_snapshots WHERE artifact_type = 'staged_import';" in down.getvalue()
    )


def _insert_review(connection: Connection, review_id: str, project_id: str) -> None:
    connection.execute(
        text(
            f"INSERT INTO reviews (id, {_owner(connection)}, job_id, verdict, summary, "
            "revision_ordinal, "
            f"created_at) VALUES ('{review_id}', '{project_id}', 'job-1', 'nearly_ready', "
            f"'It reads well.', 1, {_AT})"
        )
    )


def _insert_review_note(
    connection: Connection, note_id: str, review_id: str, project_id: str
) -> None:
    connection.execute(
        text(
            f"INSERT INTO review_notes (id, review_id, {_owner(connection)}, position, kind, "
            "body, scope, "
            f"quote, status) VALUES ('{note_id}', '{review_id}', '{project_id}', 0, 'style', "
            "'Tighten the opening.', 'article', '', 'open')"
        )
    )


def _project_with_a_review(connection: Connection, project_id: str) -> None:
    _insert_project_with_a_revision(connection, project_id)
    _insert_review(connection, f"review-{project_id}", project_id)
    _insert_review_note(connection, f"note-{project_id}", f"review-{project_id}", project_id)


def test_adding_reviews_keeps_the_projects_of_a_database_in_use_without_a_line_for_the_editor(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0010_mcp_import")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, review_brief FROM articles")).all() == [
            ("p1", None)
        ]
        for table in REVIEW_TABLES:
            assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_downgrading_removes_the_reviews_and_the_line_for_the_editor_and_keeps_the_projects(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_review(connection, "p1")
        connection.execute(text("UPDATE articles SET review_brief = 'for engineers'"))

    command.downgrade(cfg, "0010_mcp_import")

    assert _tables(engine) == set(Base.metadata.tables) - REVIEW_TABLES - ARTICLE_TABLES
    assert "review_brief" not in {
        column["name"] for column in inspect(engine).get_columns("projects")
    }
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM projects")).scalars().all() == ["p1"]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_project_takes_its_reviews_and_their_notes(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        for project_id in ("doomed", "kept"):
            _project_with_a_review(connection, project_id)

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM projects WHERE id = 'doomed'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM reviews")).scalars().all() == ["review-kept"]
        assert connection.execute(text("SELECT id FROM review_notes")).scalars().all() == [
            "note-kept"
        ]
    engine.dispose()


def test_in_a_migrated_database_deleting_a_review_takes_its_notes(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_review(connection, "p1")

    with engine.begin() as connection:
        connection.execute(text("DELETE FROM reviews WHERE id = 'review-p1'"))

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM review_notes")).scalar() == 0
        assert connection.execute(text("SELECT id FROM projects")).scalars().all() == ["p1"]
    engine.dispose()


def test_a_migrated_database_refuses_reviews_and_notes_that_belong_to_nothing(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_review(connection, "p1")

    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_review(connection, "orphan", "no-such-project")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_review_note(connection, "orphan", "no-such-review", "p1")
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _insert_review_note(connection, "orphan", "review-p1", "no-such-project")
    engine.dispose()


def test_the_line_for_the_editor_is_held_to_the_length_the_model_is_given(tmp_path: Path) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = create_engine(_url(tmp_path))

    columns = {found["name"]: found for found in inspect(engine).get_columns("articles")}

    assert (str(columns["review_brief"]["type"]), columns["review_brief"]["nullable"]) == (
        "VARCHAR(500)",
        True,
    )
    engine.dispose()


def test_the_migration_for_reviews_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: new tables and one added column."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    up, down = io.StringIO(), io.StringIO()
    cfg.output_buffer = up
    command.upgrade(cfg, "0010_mcp_import:0011_editorial_review", sql=True)
    cfg.output_buffer = down
    command.downgrade(cfg, "0011_editorial_review:0010_mcp_import", sql=True)

    written = up.getvalue()
    assert "CREATE TABLE reviews (" in written and "CREATE TABLE review_notes (" in written
    assert "CONSTRAINT fk_review_notes_review_id_reviews FOREIGN KEY(review_id)" in written
    assert "ON DELETE CASCADE" in written
    assert "target JSON," in written
    assert "ALTER TABLE projects ADD COLUMN review_brief VARCHAR(500);" in written
    assert "_alembic_tmp" not in written + down.getvalue()
    assert "ALTER TABLE projects DROP COLUMN review_brief;" in down.getvalue()
    for table in ("review_notes", "reviews"):
        assert f"DROP TABLE {table};" in down.getvalue()


def test_a_migrated_database_keeps_the_kind_of_a_note_as_plain_text_so_a_new_kind_needs_none(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_review(connection, "r1", "p1")
        for number, kind in enumerate(("accuracy", "language")):
            connection.execute(
                text(
                    "INSERT INTO review_notes (id, review_id, article_id, position, kind, body, "
                    f"scope, quote, status) VALUES ('n{number}', 'r1', 'p1', {number}, '{kind}', "
                    "'Words.', 'article', '', 'open')"
                )
            )

    columns = {found["name"]: found for found in inspect(engine).get_columns("review_notes")}

    assert str(columns["kind"]["type"]) == "VARCHAR(32)"
    assert inspect(engine).get_check_constraints("review_notes") == []
    with engine.connect() as connection:
        kinds = connection.execute(text("SELECT kind FROM review_notes ORDER BY position"))
        assert kinds.scalars().all() == ["accuracy", "language"]
    engine.dispose()


def test_the_kind_of_a_note_is_plain_text_on_postgresql_too() -> None:
    """Written out for PostgreSQL without a connection: a VARCHAR with no check on its values."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    written = io.StringIO()
    cfg.output_buffer = written
    command.upgrade(cfg, "0010_mcp_import:head", sql=True)

    table = written.getvalue().split("CREATE TABLE review_notes (")[1].split(");")[0]
    assert "kind VARCHAR(32) NOT NULL," in table
    assert "CHECK" not in table.upper()


def test_adding_the_job_of_an_operation_keeps_the_operations_of_a_database_in_use(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0011_editorial_review")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_operation(connection, "o1", "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT id, project_id, job_id FROM operations")).all() == [
            ("o1", "p1", None)
        ]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    indexes = {
        found["name"]: found["column_names"] for found in inspect(engine).get_indexes("operations")
    }
    assert indexes["ix_operations_job_id"] == ["job_id"]
    engine.dispose()


def test_downgrading_removes_the_job_of_an_operation_and_keeps_the_operation(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_operation(connection, "o1", "p1")
        connection.execute(text("UPDATE operations SET job_id = 'job-1'"))

    command.downgrade(cfg, "0011_editorial_review")

    assert "job_id" not in {column["name"] for column in inspect(engine).get_columns("operations")}
    assert "ix_operations_job_id" not in {
        found["name"] for found in inspect(engine).get_indexes("operations")
    }
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM operations")).scalars().all() == ["o1"]
    engine.dispose()


def test_the_migration_for_the_job_of_an_operation_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: one added column and its index."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    up, down = io.StringIO(), io.StringIO()
    cfg.output_buffer = up
    command.upgrade(cfg, "0011_editorial_review:0012_operation_job", sql=True)
    cfg.output_buffer = down
    command.downgrade(cfg, "0012_operation_job:0011_editorial_review", sql=True)

    written = up.getvalue()
    assert "ALTER TABLE operations ADD COLUMN job_id VARCHAR;" in written
    assert "CREATE INDEX ix_operations_job_id ON operations (job_id);" in written
    assert "_alembic_tmp" not in written + down.getvalue()
    assert "DROP INDEX ix_operations_job_id;" in down.getvalue()
    assert "ALTER TABLE operations DROP COLUMN job_id;" in down.getvalue()


def test_adding_rounds_makes_the_review_there_is_the_first_and_its_notes_ones_that_could_be_left(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    engine = create_engine(_url(tmp_path))
    command.upgrade(cfg, "0012_operation_job")
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_review(connection, "p1")

    command.upgrade(cfg, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT round FROM reviews")).scalars().all() == [1]
        assert connection.execute(text("SELECT weight FROM review_notes")).scalars().all() == [
            "could"
        ]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    columns = {found["name"]: found for found in inspect(engine).get_columns("review_notes")}
    assert (str(columns["weight"]["type"]), columns["weight"]["nullable"]) == ("VARCHAR(32)", False)
    assert inspect(engine).get_check_constraints("review_notes") == []
    engine.dispose()


def test_a_migrated_database_numbers_a_review_as_the_first_and_weighs_a_note_as_optional(
    tmp_path: Path,
) -> None:
    command.upgrade(_config(_url(tmp_path)), "head")
    engine = create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _project_with_a_review(connection, "p1")
        connection.execute(
            text(
                "INSERT INTO review_notes (id, review_id, article_id, position, kind, weight, "
                "body, scope, quote, status) VALUES ('n2', 'review-p1', 'p1', 1, 'language', "
                "'must', 'Cut it.', 'article', '', 'open')"
            )
        )

    with engine.connect() as connection:
        found = connection.execute(text("SELECT id, weight FROM review_notes ORDER BY position"))
        assert found.all() == [("note-p1", "could"), ("n2", "must")]
        assert connection.execute(text("SELECT round FROM reviews")).scalars().all() == [1]
    engine.dispose()


def test_downgrading_keeps_only_the_latest_review_of_each_project_without_its_rounds(
    tmp_path: Path,
) -> None:
    cfg = _config(_url(tmp_path))
    command.upgrade(cfg, "head")
    engine = groundscribe.db.create_engine(_url(tmp_path))
    with engine.begin() as connection:
        _insert_user(connection, "writer")
        _insert_project_with_a_revision(connection, "p1")
        _insert_project_with_a_revision(connection, "p2")
        for project in ("p1", "p2"):
            for number in (1, 2, 3):
                review_id = f"{project}-r{number}"
                _insert_review(connection, review_id, project)
                connection.execute(
                    text(f"UPDATE reviews SET round = {number} WHERE id = '{review_id}'")
                )
                _insert_review_note(connection, f"{review_id}-n", review_id, project)
        connection.execute(text("DELETE FROM reviews WHERE id = 'p2-r2'"))

    command.downgrade(cfg, "0012_operation_job")

    reviews = {column["name"] for column in inspect(engine).get_columns("reviews")}
    notes = {column["name"] for column in inspect(engine).get_columns("review_notes")}
    assert "round" not in reviews and "weight" not in notes
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM reviews ORDER BY id")).scalars().all() == [
            "p1-r3",
            "p2-r3",
        ]
        assert connection.execute(
            text("SELECT id FROM review_notes ORDER BY id")
        ).scalars().all() == ["p1-r3-n", "p2-r3-n"]
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    engine.dispose()


def test_the_migration_for_rounds_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: two added columns, and a downgrade."""
    cfg = _config("postgresql+psycopg://writer@localhost/groundscribe")

    up, down = io.StringIO(), io.StringIO()
    cfg.output_buffer = up
    command.upgrade(cfg, "0012_operation_job:0013_review_rounds", sql=True)
    cfg.output_buffer = down
    command.downgrade(cfg, "0013_review_rounds:0012_operation_job", sql=True)

    written = up.getvalue()
    assert "ALTER TABLE reviews ADD COLUMN round INTEGER DEFAULT '1' NOT NULL;" in written
    assert (
        "ALTER TABLE review_notes ADD COLUMN weight VARCHAR(32) DEFAULT 'could' NOT NULL;"
        in written
    )
    assert "CHECK" not in written.upper()
    assert "_alembic_tmp" not in written + down.getvalue()
    assert "DELETE FROM review_notes WHERE review_id IN" in down.getvalue()
    assert "ALTER TABLE review_notes DROP COLUMN weight;" in down.getvalue()
    assert "ALTER TABLE reviews DROP COLUMN round;" in down.getvalue()
