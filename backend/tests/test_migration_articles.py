"""Migration 0014: a project that was its article becomes a project with one article.

The scenario is a database as 0013 leaves it, with everything a writer's data holds: projects
with versions, claims with evidence and history, comments with the edits proposed for them, a
review with its rounds and notes, jobs, and operations with their model calls. It is migrated
up, down and up again, on SQLite and, when a PostgreSQL test database is named, on that.
"""

from __future__ import annotations

import io
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, Engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

import groundscribe.db
from groundscribe.db import Base

ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"

_AT = "'2026-01-02 03:04:05'"

#: The kinds of work that are one article's; what else a job or an operation is, it is not.
_ARTICLE_KINDS = (
    "check_claims",
    "draft_article",
    "propose_edits",
    "revise_article",
    "review_article",
)

#: Every table the migration touches, with the columns that name a project there before it.
_ARTICLE_TABLES = (
    "revisions",
    "claims",
    "comments",
    "edit_proposals",
    "edit_proposal_comments",
    "reviews",
    "review_notes",
)

#: Tables whose rows the migration must carry over without a change, whatever else it does.
_UNTOUCHED = (
    "users",
    "artifact_snapshots",
    "sources",
    "source_revisions",
    "source_segments",
    "claim_evidence",
    "claim_events",
    "job_events",
    "model_invocations",
    "staged_imports",
)

_ALL_TABLES = ("projects", *_ARTICLE_TABLES, *_UNTOUCHED, "jobs", "operations")


def _config(url: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(ALEMBIC_DIR))
    # configparser reads a percent sign as the start of an interpolation.
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def _run(connection: Connection, statement: str) -> None:
    connection.execute(text(statement))


def _snapshot(connection: Connection, snapshot_id: str) -> None:
    _run(
        connection,
        "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, content_hash, "
        f"content_location, size) VALUES ('{snapshot_id}', 1, 'document', 'h', 'h', 1)",
    )


def _old_project(
    connection: Connection,
    project_id: str,
    owner: str,
    *,
    title: str,
    custom: bool,
    versions: int,
    brief: str | None = None,
) -> None:
    """A project as 0013 holds it: its title, its head revision and etag, and its versions."""
    _run(
        connection,
        "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at, "
        f"document_etag, review_brief) VALUES ('{project_id}', '{owner}', '{title}', "
        f"{str(custom).lower()}, {_AT}, '2026-02-03 04:05:06', 'etag-{project_id}', "
        f"{'NULL' if brief is None else repr(brief)})",
    )
    for ordinal in range(1, versions + 1):
        kind = "created" if ordinal == 1 else "saved"
        snapshot_id = f"snap-{project_id}-{ordinal}"
        _snapshot(connection, snapshot_id)
        _run(
            connection,
            "INSERT INTO revisions (id, project_id, ordinal, snapshot_id, kind, summary, "
            f"word_count, created_at, updated_at) VALUES ('rev-{project_id}-{ordinal}', "
            f"'{project_id}', {ordinal}, '{snapshot_id}', '{kind}', 'Version {ordinal}', "
            f"{ordinal * 10}, {_AT}, {_AT})",
        )
    _run(
        connection,
        f"UPDATE projects SET head_revision_id = 'rev-{project_id}-{versions}' "
        f"WHERE id = '{project_id}'",
    )


def _old_source(connection: Connection, project_id: str) -> None:
    _snapshot(connection, f"orig-{project_id}")
    _run(
        connection,
        "INSERT INTO sources (id, project_id, name, media_type, role, created_at, updated_at) "
        f"VALUES ('src-{project_id}', '{project_id}', 'notes.md', 'text/markdown', 'source', "
        f"{_AT}, {_AT})",
    )
    _run(
        connection,
        "INSERT INTO source_revisions (id, source_id, ordinal, file_name, original_snapshot_id, "
        "size_bytes, content_hash, status, locator_kind, segment_count, char_count, created_at) "
        f"VALUES ('srev-{project_id}', 'src-{project_id}', 1, 'notes.md', 'orig-{project_id}', 1, "
        f"'h', 'ready', 'line', 1, 1, {_AT})",
    )
    _run(
        connection,
        f"UPDATE sources SET current_revision_id = 'srev-{project_id}' "
        f"WHERE id = 'src-{project_id}'",
    )
    _run(
        connection,
        "INSERT INTO source_segments (id, revision_id, ordinal, kind, text, text_hash, "
        f"char_start, char_end, locator) VALUES ('seg-{project_id}', 'srev-{project_id}', 0, "
        "'paragraph', 'x', 'h', 0, 1, '{\"line_start\": 1, \"line_end\": 1}')",
    )


def _old_claims(connection: Connection, project_id: str, count: int) -> None:
    for number in range(count):
        claim = f"claim-{project_id}-{number}"
        _run(
            connection,
            "INSERT INTO claims (id, project_id, text, text_hash, state, kind, origin, attached, "
            f"created_at, updated_at) VALUES ('{claim}', '{project_id}', '6 of 10 passed', 'h', "
            f"'evidence_linked', 'factual', 'author', true, {_AT}, {_AT})",
        )
        _run(
            connection,
            "INSERT INTO claim_evidence (id, claim_id, source_id, source_revision_ordinal, "
            f"segment_ordinal, stance, attached_by, stale, created_at) VALUES ('ev-{claim}', "
            f"'{claim}', 'src-{project_id}', 1, 0, 'cited', 'author', false, {_AT})",
        )
        for sequence in (1, 2):
            _run(
                connection,
                "INSERT INTO claim_events (id, claim_id, sequence, kind, actor, summary, "
                f"created_at) VALUES ('evt-{claim}-{sequence}', '{claim}', {sequence}, 'created', "
                f"'author', 'Marked as a claim.', {_AT})",
            )


def _old_comments(connection: Connection, project_id: str, ids: tuple[str, ...]) -> None:
    """Comments with the given ids, and one edit proposal that answers all of them."""
    for comment_id in ids:
        _run(
            connection,
            "INSERT INTO comments (project_id, id, body, quote, scope, status, created_at, "
            f"updated_at) VALUES ('{project_id}', '{comment_id}', 'Shorten this.', "
            f"'A long sentence.', 'selection', 'proposed', {_AT}, {_AT})",
        )
    _run(
        connection,
        "INSERT INTO comments (project_id, id, body, quote, scope, status, created_at, "
        f"updated_at) VALUES ('{project_id}', 'note-{project_id}', 'Open with the result.', '', "
        f"'article', 'pending', {_AT}, {_AT})",
    )
    _run(
        connection,
        "INSERT INTO edit_proposals (id, project_id, job_id, in_scope, target, original, "
        "replacement, unverified_figures, revision_ordinal, status, created_at) VALUES "
        f"('prop-{project_id}', '{project_id}', 'job-edits-{project_id}', true, '{{}}', "
        f"'A long sentence.', 'Short.', '[]', 1, 'pending', {_AT})",
    )
    for comment_id in ids:
        _run(
            connection,
            "INSERT INTO edit_proposal_comments (proposal_id, comment_id, project_id) VALUES "
            f"('prop-{project_id}', '{comment_id}', '{project_id}')",
        )


def _old_review(connection: Connection, project_id: str, rounds: int) -> None:
    for number in range(1, rounds + 1):
        review = f"review-{project_id}-{number}"
        _run(
            connection,
            "INSERT INTO reviews (id, project_id, job_id, round, verdict, summary, "
            f"revision_ordinal, created_at) VALUES ('{review}', '{project_id}', "
            f"'job-review-{project_id}', {number}, 'nearly_ready', 'It reads well.', 1, {_AT})",
        )
        for position in range(2):
            _run(
                connection,
                "INSERT INTO review_notes (id, review_id, project_id, position, kind, weight, "
                f"body, scope, quote, status) VALUES ('{review}-n{position}', '{review}', "
                f"'{project_id}', {position}, 'style', 'could', 'Tighten the opening.', "
                "'article', '', 'open')",
            )


def _old_work(connection: Connection, project_id: str, owner: str) -> None:
    """Jobs and operations of every kind there is, with the project they were run for."""
    for number, kind in enumerate(_ARTICLE_KINDS):
        job = f"job-{kind}-{project_id}"
        _run(
            connection,
            "INSERT INTO jobs (id, kind, status, user_id, project_id, dedupe_key, active_key, "
            "payload, result, attempts, max_attempts, created_at) VALUES "
            f"('{job}', '{kind}', 'pending', '{owner}', '{project_id}', '{kind}:{project_id}', "
            f"'{kind}:{project_id}', '{{}}', '{{}}', 0, 1, {_AT})",
        )
        _run(
            connection,
            "INSERT INTO job_events (id, job_id, sequence, type, payload, created_at) "
            f"VALUES ('event-{job}', '{job}', 0, 'progress', '{{}}', {_AT})",
        )
        operation = f"op-{kind}-{project_id}"
        _run(
            connection,
            "INSERT INTO operations (id, kind, user_id, project_id, job_id, status, started_at) "
            f"VALUES ('{operation}', '{kind}', '{owner}', '{project_id}', '{job}', 'succeeded', "
            f"{_AT})",
        )
        _run(
            connection,
            "INSERT INTO model_invocations (id, operation_id, attempt_ordinal, outcome, "
            "api_type, model, template_id, template_version, input_tokens, output_tokens, "
            f"started_at) VALUES ('call-{operation}', '{operation}', 1, 'accepted', 'fake', "
            f"'fake-1', 't', 'v1', {number}, {number}, {_AT})",
        )
    # Reading a source belongs to the project and to no article, and so does a connection test.
    _run(
        connection,
        "INSERT INTO jobs (id, kind, status, user_id, project_id, dedupe_key, payload, result, "
        "attempts, max_attempts, created_at) VALUES "
        f"('job-extract-{project_id}', 'extract_source', 'succeeded', '{owner}', '{project_id}', "
        f"'extract:{project_id}', '{{}}', '{{}}', 1, 3, {_AT})",
    )
    _run(
        connection,
        "INSERT INTO operations (id, kind, user_id, project_id, status, started_at) VALUES "
        f"('op-test-{project_id}', 'test_connection', '{owner}', '{project_id}', 'succeeded', "
        f"{_AT})",
    )


def _old_database(connection: Connection) -> None:
    """Three projects of two writers, as 0013 holds them."""
    for user in ("writer", "other"):
        _run(
            connection,
            "INSERT INTO users (id, login, display_name, role, created_at) "
            f"VALUES ('{user}', '{user}', '{user}', 'user', {_AT})",
        )
    # A long history, a source with evidence, comments, a review, and every kind of work.
    _old_project(
        connection,
        "p1",
        "writer",
        title="Notes on a failed retrieval eval",
        custom=False,
        versions=4,
        brief="for engineers",
    )
    _old_source(connection, "p1")
    _old_claims(connection, "p1", 2)
    _old_comments(connection, "p1", ("c1", "c2"))
    _old_review(connection, "p1", 2)
    _old_work(connection, "p1", "writer")
    # The title the writer chose, and nothing else.
    _old_project(connection, "p2", "writer", title="Kept as named", custom=True, versions=1)
    _old_source(connection, "p2")
    # Another writer's project, whose comment has an id another project's comment has too.
    _old_project(connection, "p3", "other", title="Theirs", custom=False, versions=2)
    _old_source(connection, "p3")
    _old_claims(connection, "p3", 1)
    _old_comments(connection, "p3", ("c1",))
    _old_work(connection, "p3", "other")
    # Work that belonged to a project since deleted, and to none.
    _run(
        connection,
        "INSERT INTO jobs (id, kind, status, user_id, dedupe_key, payload, result, attempts, "
        f"max_attempts, created_at) VALUES ('job-orphan', 'check_claims', 'failed', 'writer', "
        f"'check:gone', '{{}}', '{{}}', 1, 1, {_AT})",
    )
    _run(
        connection,
        "INSERT INTO operations (id, kind, user_id, status, started_at) "
        f"VALUES ('op-orphan', 'draft_article', 'writer', 'failed', {_AT})",
    )
    _run(
        connection,
        "INSERT INTO artifact_snapshots (id, schema_version, artifact_type, content_hash, "
        "content_location, size) VALUES ('staged', 1, 'staged_import', 'h', 'h', 1)",
    )
    _run(
        connection,
        "INSERT INTO staged_imports (id, user_id, project_id, items, staged_bytes, created_at, "
        f"expires_at) VALUES ('batch-p1', 'writer', 'p1', '[]', 0, {_AT}, {_AT})",
    )


def _in_order(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The rows in an order that depends on what they hold, and not on how they came."""
    return sorted(rows, key=lambda row: repr(sorted(row.items())))


def _dump(connection: Connection, table: str) -> list[dict[str, Any]]:
    """Every row of a table, as column name to value, in a fixed order."""
    rows = connection.execute(text(f"SELECT * FROM {table}")).mappings().all()
    return _in_order([dict(row) for row in rows])


def _dump_everything(connection: Connection, tables: tuple[str, ...]) -> dict[str, Any]:
    return {table: _dump(connection, table) for table in tables}


def _without(rows: list[dict[str, Any]], *columns: str) -> list[dict[str, Any]]:
    return [{key: value for key, value in row.items() if key not in columns} for row in rows]


def _renamed(rows: list[dict[str, Any]], old: str, new: str) -> list[dict[str, Any]]:
    return _in_order(
        [{(new if key == old else key): value for key, value in row.items()} for row in rows]
    )


def _check_upgraded(connection: Connection, before: dict[str, Any]) -> None:
    """What the migration must leave, row for row, given what it started from."""
    projects, articles = _dump(connection, "projects"), _dump(connection, "articles")

    # Every project is still there, with the name it had and what it held besides the article,
    # and has exactly one article.
    held_by_the_article = ("head_revision_id", "document_etag", "review_brief")
    assert projects == _in_order(_without(before["projects"], *held_by_the_article))
    assert len(articles) == len(before["projects"]) == 3

    # The article takes the project's title, its state, its head, its hash and its line.
    old = {row["id"]: row for row in before["projects"]}
    for article in articles:
        project = old[article["project_id"]]
        assert article["id"] == project["id"]
        assert (
            article["title"],
            article["title_is_custom"],
            article["created_at"],
            article["updated_at"],
            article["head_revision_id"],
            article["document_etag"],
            article["review_brief"],
        ) == (
            project["title"],
            project["title_is_custom"],
            project["created_at"],
            project["updated_at"],
            project["head_revision_id"],
            project["document_etag"],
            project["review_brief"],
        )

    # What hung from the project hangs from the article, with every other column as it was.
    for table in _ARTICLE_TABLES:
        assert _dump(connection, table) == _renamed(before[table], "project_id", "article_id"), (
            table
        )
    # What was not about one article is untouched.
    for table in _UNTOUCHED:
        assert _dump(connection, table) == before[table], table

    # Work keeps its project, and is an article's when it was article work.
    for table in ("jobs", "operations"):
        now = _dump(connection, table)
        assert _in_order(_without(now, "article_id")) == before[table], table
        for row in now:
            was_article_work = row["project_id"] is not None and row["kind"] in _ARTICLE_KINDS
            assert row["article_id"] == (row["project_id"] if was_article_work else None), row

    # Rows that should be linked are: nothing points at a project that is not there.
    names = inspect(connection)
    for table in (*_ARTICLE_TABLES, "jobs", "operations"):
        assert "article_id" in {column["name"] for column in names.get_columns(table)}
    assert "project_id" not in {column["name"] for column in names.get_columns("revisions")}
    assert {column["name"] for column in names.get_columns("projects")} == {
        "id",
        "user_id",
        "title",
        "title_is_custom",
        "created_at",
        "updated_at",
    }


def _check_downgraded(connection: Connection, before: dict[str, Any]) -> None:
    """The database as it was, every row of every table."""
    assert _dump_everything(connection, _ALL_TABLES) == {
        table: before[table] for table in _ALL_TABLES
    }
    assert "articles" not in inspect(connection).get_table_names()


def _check_constraints_after_upgrade(engine: Engine) -> None:
    """What the database refuses and does once it is migrated, as the mapped schema says."""
    with engine.begin() as connection:
        # A project can hold more articles, each with its own versions numbered from 1.
        _run(
            connection,
            "INSERT INTO articles (id, project_id, title, title_is_custom, created_at, "
            "updated_at, document_etag) VALUES ('second', 'p1', 'Second', false, "
            f"{_AT}, {_AT}, 'etag')",
        )
        _snapshot(connection, "snap-second")
        _run(
            connection,
            "INSERT INTO revisions (id, article_id, ordinal, snapshot_id, kind, word_count, "
            "created_at, updated_at) VALUES ('rev-second-1', 'second', 1, 'snap-second', "
            f"'created', 0, {_AT}, {_AT})",
        )
        # The same comment id again in another article of the same project.
        _run(
            connection,
            "INSERT INTO comments (article_id, id, body, quote, status, created_at, updated_at) "
            f"VALUES ('second', 'c1', 'Again.', '', 'pending', {_AT}, {_AT})",
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _run(
            connection,
            "INSERT INTO revisions (id, article_id, ordinal, snapshot_id, kind, word_count, "
            "created_at, updated_at) VALUES ('rev-dup', 'second', 1, 'snap-second', "
            f"'saved', 0, {_AT}, {_AT})",
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        _run(
            connection,
            "INSERT INTO claims (id, article_id, text, text_hash, state, kind, origin, "
            f"attached, created_at, updated_at) VALUES ('orphan', 'no-such-article', 'x', 'h', "
            f"'unchecked', 'unknown', 'author', true, {_AT}, {_AT})",
        )
    with pytest.raises(IntegrityError), engine.begin() as connection:
        # The comment is p1's first article's, and the answer says it is the second's.
        _run(
            connection,
            "INSERT INTO edit_proposals (id, article_id, job_id, in_scope, target, original, "
            "replacement, unverified_figures, revision_ordinal, status, created_at) VALUES "
            f"('wrong', 'second', 'j', true, '{{}}', 'a', 'b', '[]', 1, 'pending', {_AT})",
        )
        _run(
            connection,
            "INSERT INTO edit_proposal_comments (proposal_id, comment_id, article_id) "
            "VALUES ('wrong', 'c2', 'second')",
        )

    # Deleting one article takes what hangs from it and clears it from the work, and no more.
    with engine.begin() as connection:
        _run(connection, "DELETE FROM articles WHERE id = 'p1'")
    with engine.connect() as connection:
        for table in ("revisions", "claims", "comments", "edit_proposals", "reviews"):
            held = connection.execute(text(f"SELECT DISTINCT article_id FROM {table}"))
            assert "p1" not in held.scalars().all(), table
        assert connection.execute(text("SELECT count(*) FROM review_notes")).scalar() == 0
        assert connection.execute(text("SELECT count(*) FROM claim_events")).scalar() == 1 * 2
        # The article is cleared from its jobs and operations, which keep their project.
        assert connection.execute(
            text("SELECT project_id, article_id FROM jobs WHERE id = 'job-check_claims-p1'")
        ).one() == ("p1", None)
        assert connection.execute(
            text("SELECT project_id, article_id FROM operations WHERE id = 'op-draft_article-p1'")
        ).one() == ("p1", None)
        # The project, its sources and its second article stay.
        assert connection.execute(text("SELECT count(*) FROM projects")).scalar() == 3
        assert (
            connection.execute(
                text("SELECT count(*) FROM sources WHERE project_id = 'p1'")
            ).scalar()
            == 1
        )
        assert connection.execute(
            text("SELECT id FROM articles WHERE project_id = 'p1'")
        ).scalars().all() == ["second"]
    # Deleting the project takes its articles with it.
    with engine.begin() as connection:
        _run(connection, "DELETE FROM projects WHERE id = 'p1'")
    with engine.connect() as connection:
        assert (
            connection.execute(
                text("SELECT count(*) FROM articles WHERE project_id = 'p1'")
            ).scalar()
            == 0
        )
        assert (
            connection.execute(text("SELECT count(*) FROM comments WHERE id = 'c1'")).scalar() == 1
        )


def _tables(engine: Engine) -> set[str]:
    return set(inspect(engine).get_table_names()) - {"alembic_version"}


def _matches_the_models(engine: Engine) -> None:
    """The migrated schema is the one the mapped classes declare, constraints and indexes too."""
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def _foreign_keys_hold(engine: Engine) -> None:
    """On SQLite, which can be told to check, that no row points at nothing."""
    if engine.dialect.name == "sqlite":
        with engine.connect() as connection:
            assert connection.execute(text("PRAGMA foreign_key_check")).all() == []


def _round_trip(config: Config, engine: Engine) -> None:
    command.upgrade(config, "0013_review_rounds")
    with engine.begin() as connection:
        _old_database(connection)
    with engine.connect() as connection:
        before = _dump_everything(connection, _ALL_TABLES)
    assert len(before["claims"]) == 3 and len(before["review_notes"]) == 4
    assert len(before["jobs"]) == 13 and len(before["operations"]) == 13

    command.upgrade(config, "0014_articles")
    with engine.connect() as connection:
        _check_upgraded(connection, before)
        upgraded = _dump_everything(connection, (*_ALL_TABLES, "articles"))
    _foreign_keys_hold(engine)

    command.downgrade(config, "0013_review_rounds")
    with engine.connect() as connection:
        _check_downgraded(connection, before)
    _foreign_keys_hold(engine)

    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert _dump_everything(connection, (*_ALL_TABLES, "articles")) == upgraded
    _foreign_keys_hold(engine)
    _matches_the_models(engine)

    _check_constraints_after_upgrade(engine)


def _head_user(connection: Connection) -> None:
    _run(
        connection,
        "INSERT INTO users (id, login, display_name, role, created_at) "
        f"VALUES ('writer', 'writer', 'writer', 'user', {_AT})",
    )


def _head_project(connection: Connection, project: str) -> None:
    _run(
        connection,
        "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at) "
        f"VALUES ('{project}', 'writer', 'Project {project}', true, {_AT}, {_AT})",
    )


def _head_article(connection: Connection, article: str, project: str) -> None:
    """An article with one version, in a database that has migrated."""
    _snapshot(connection, f"snap-{article}")
    _run(
        connection,
        "INSERT INTO articles (id, project_id, title, title_is_custom, created_at, "
        "updated_at, document_etag) VALUES "
        f"('{article}', '{project}', 'Article {article}', true, {_AT}, {_AT}, "
        f"'etag-{article}')",
    )
    _run(
        connection,
        "INSERT INTO revisions (id, article_id, ordinal, snapshot_id, kind, word_count, "
        f"created_at, updated_at) VALUES ('rev-{article}', '{article}', 1, "
        f"'snap-{article}', 'created', 0, {_AT}, {_AT})",
    )
    _run(
        connection,
        f"UPDATE articles SET head_revision_id = 'rev-{article}' WHERE id = '{article}'",
    )


def _head_work(connection: Connection, name: str, project: str, article: str | None) -> None:
    """A waiting job and an operation of an article's kind, with the keys of that article."""
    key = f"revise:{article or name}"
    _run(
        connection,
        "INSERT INTO jobs (id, kind, status, user_id, project_id, article_id, dedupe_key, "
        "active_key, payload, result, attempts, max_attempts, created_at) VALUES "
        f"('job-{name}', 'revise_article', 'pending', 'writer', '{project}', "
        f"{'NULL' if article is None else repr(article)}, '{key}', '{key}', '{{}}', '{{}}', 0, 1, "
        f"{_AT})",
    )
    _run(
        connection,
        "INSERT INTO operations (id, kind, user_id, project_id, article_id, job_id, status, "
        f"started_at) VALUES ('op-{name}', 'revise_article', 'writer', '{project}', "
        f"{'NULL' if article is None else repr(article)}, 'job-{name}', 'succeeded', {_AT})",
    )


def _work(connection: Connection) -> dict[str, tuple[Any, ...]]:
    """What each job and operation says about its project, its article and its key."""
    jobs = connection.execute(text("SELECT id, project_id, active_key FROM jobs")).all()
    operations = connection.execute(text("SELECT id, project_id FROM operations")).all()
    return {row[0]: tuple(row[1:]) for row in (*jobs, *operations)}


def _schema_work(connection: Connection) -> dict[str, tuple[Any, ...]]:
    """The same at a version that has articles: each also names its article."""
    jobs = connection.execute(text("SELECT id, project_id, article_id, active_key FROM jobs")).all()
    operations = connection.execute(text("SELECT id, project_id, article_id FROM operations")).all()
    return {row[0]: tuple(row[1:]) for row in (*jobs, *operations)}


def _version(connection: Connection) -> str:
    return str(connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one())


def _refuses_to_drop_articles(config: Config, engine: Engine) -> None:
    command.upgrade(config, "head")
    with engine.begin() as connection:
        _head_user(connection)
        for project in ("crowded", "single", "empty"):
            _head_project(connection, project)
        for article, project in (("a1", "crowded"), ("a2", "crowded"), ("a3", "single")):
            _head_article(connection, article, project)
        # Work was started for the project before its last article was deleted.
        _head_work(connection, "empty", "empty", None)

    with pytest.raises(RuntimeError) as refusal:
        command.downgrade(config, "0013_review_rounds")

    # The message says which projects, and how many articles each has; nothing was changed.
    assert str(refusal.value) == (
        "This database cannot go back to a version where a project is one article. "
        "Projects with several articles: 'Project crowded' (2 articles). Delete the articles "
        "you do not want to keep, or the project, and downgrade again."
    )
    assert "articles" in _tables(engine)
    with engine.connect() as connection:
        assert _version(connection) == "0014_articles"
        assert connection.execute(text("SELECT count(*) FROM articles")).scalar() == 3
        assert "article_id" in {c["name"] for c in inspect(connection).get_columns("revisions")}

    # With the extra article gone, a project with none comes back with no revision, and goes
    # forward again with no article.
    with engine.begin() as connection:
        _run(connection, "DELETE FROM articles WHERE id = 'a2'")
    command.downgrade(config, "0013_review_rounds")
    with engine.connect() as connection:
        found = connection.execute(
            text("SELECT id, title, head_revision_id, document_etag FROM projects ORDER BY id")
        ).all()
        assert found == [
            ("crowded", "Project crowded", "rev-a1", "etag-a1"),
            ("empty", "Project empty", None, ""),
            ("single", "Project single", "rev-a3", "etag-a3"),
        ]
        assert connection.execute(
            text("SELECT id, project_id FROM revisions ORDER BY id")
        ).all() == [("rev-a1", "crowded"), ("rev-a3", "single")]
        # The work the project's last article left is nobody's, as a deleted project's is.
        assert _work(connection) == {"job-empty": (None, "revise:empty"), "op-empty": (None,)}
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT id, project_id FROM articles ORDER BY id")
        ).all() == [("crowded", "crowded"), ("single", "single")]
        assert _schema_work(connection) == {
            "job-empty": (None, None, "revise:empty"),
            "op-empty": (None, None),
        }
    _foreign_keys_hold(engine)


def _work_of_a_deleted_article_stays_with_nobody(config: Config, engine: Engine) -> None:
    command.upgrade(config, "head")
    with engine.begin() as connection:
        _head_user(connection)
        _head_project(connection, "p1")
        _head_article(connection, "first", "p1")
        _head_article(connection, "second", "p1")
        _head_work(connection, "first", "p1", "first")
        _head_work(connection, "second", "p1", "second")
        _run(connection, "DELETE FROM articles WHERE id = 'first'")
    with engine.connect() as connection:
        assert _schema_work(connection) == {
            "job-first": ("p1", None, "revise:first"),
            "op-first": ("p1", None),
            "job-second": ("p1", "second", "revise:second"),
            "op-second": ("p1", "second"),
        }

    command.downgrade(config, "0013_review_rounds")
    with engine.connect() as connection:
        # What was the deleted article's names no project; what was the other's names its project,
        # and so do its keys.
        assert _work(connection) == {
            "job-first": (None, "revise:first"),
            "op-first": (None,),
            "job-second": ("p1", "revise:p1"),
            "op-second": ("p1",),
        }
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM articles")).scalars().all() == ["p1"]
        assert _schema_work(connection) == {
            "job-first": (None, None, "revise:first"),
            "op-first": (None, None),
            "job-second": ("p1", "p1", "revise:p1"),
            "op-second": ("p1", "p1"),
        }
    _foreign_keys_hold(engine)


def _gives_work_of_a_project_with_no_revision_to_no_article(config: Config, engine: Engine) -> None:
    command.upgrade(config, "0013_review_rounds")
    with engine.begin() as connection:
        _head_user(connection)
        _run(
            connection,
            "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at, "
            f"document_etag) VALUES ('bare', 'writer', 'Bare', true, {_AT}, {_AT}, '')",
        )
        _run(
            connection,
            "INSERT INTO jobs (id, kind, status, user_id, project_id, dedupe_key, payload, "
            "result, attempts, max_attempts, created_at) VALUES ('job-bare', 'check_claims', "
            f"'failed', 'writer', 'bare', 'check:bare', '{{}}', '{{}}', 1, 1, {_AT})",
        )
        _run(
            connection,
            "INSERT INTO operations (id, kind, user_id, project_id, status, started_at) VALUES "
            f"('op-bare', 'draft_article', 'writer', 'bare', 'failed', {_AT})",
        )

    command.upgrade(config, "head")

    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM articles")).scalar() == 0
        assert _schema_work(connection) == {
            "job-bare": ("bare", None, None),
            "op-bare": ("bare", None),
        }
    _foreign_keys_hold(engine)


def _leaves_the_database_as_it_was_when_it_refuses(config: Config, engine: Engine) -> None:
    command.upgrade(config, "0013_review_rounds")
    with engine.begin() as connection:
        _old_database(connection)
        # A project the old code could not have made: versions, and no head among them. It gets
        # no article, so what hangs from it would point at nothing.
        _run(
            connection,
            "INSERT INTO projects (id, user_id, title, title_is_custom, created_at, updated_at, "
            f"document_etag) VALUES ('headless', 'writer', 'Headless', true, {_AT}, {_AT}, '')",
        )
        _snapshot(connection, "snap-headless")
        _run(
            connection,
            "INSERT INTO revisions (id, project_id, ordinal, snapshot_id, kind, word_count, "
            "created_at, updated_at) VALUES ('rev-headless', 'headless', 1, 'snap-headless', "
            f"'created', 0, {_AT}, {_AT})",
        )
    with engine.connect() as connection:
        before = _dump_everything(connection, _ALL_TABLES)

    with pytest.raises((RuntimeError, IntegrityError)):
        command.upgrade(config, "head")

    with engine.connect() as connection:
        assert _version(connection) == "0013_review_rounds"
        assert _dump_everything(connection, _ALL_TABLES) == before
    assert "articles" not in _tables(engine)
    assert "project_id" in {c["name"] for c in inspect(engine).get_columns("revisions")}
    _foreign_keys_hold(engine)


def test_the_migration_for_articles_is_plain_sql_on_postgresql() -> None:
    """Written out for PostgreSQL without a connection: a table, a copy, and altered tables, none
    of them rebuilt, and each article taking the id of its project."""
    up = io.StringIO()
    config = _config("postgresql+psycopg://writer@localhost/groundscribe")
    config.output_buffer = up
    command.upgrade(config, "0013_review_rounds:0014_articles", sql=True)

    written = up.getvalue()
    assert "CREATE TABLE articles (" in written
    assert "SELECT id, id, title, title_is_custom" in written
    for table in _ARTICLE_TABLES:
        assert f"ALTER TABLE {table} RENAME project_id TO article_id;" in written, table
    assert "ALTER TABLE jobs ADD COLUMN article_id VARCHAR;" in written
    assert "ALTER TABLE operations ADD COLUMN article_id VARCHAR;" in written
    assert "ALTER TABLE projects DROP COLUMN head_revision_id;" in written
    assert "ON DELETE CASCADE" in written and "ON DELETE SET NULL" in written
    assert "_alembic_tmp" not in written


def test_a_database_in_use_is_migrated_up_down_and_up_again_without_losing_a_row(
    tmp_path: Path,
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"
    engine = groundscribe.db.create_engine(url)
    try:
        _round_trip(_config(url), engine)
    finally:
        engine.dispose()


def test_the_downgrade_refuses_a_project_with_several_articles_and_keeps_all_the_others(
    tmp_path: Path,
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"
    engine = groundscribe.db.create_engine(url)
    try:
        _refuses_to_drop_articles(_config(url), engine)
    finally:
        engine.dispose()


def test_the_work_of_the_article_a_downgrade_found_deleted_is_given_to_no_article(
    tmp_path: Path,
) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"
    engine = groundscribe.db.create_engine(url)
    try:
        _work_of_a_deleted_article_stays_with_nobody(_config(url), engine)
    finally:
        engine.dispose()


def test_the_work_of_a_project_with_no_revision_is_given_to_no_article(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"
    engine = groundscribe.db.create_engine(url)
    try:
        _gives_work_of_a_project_with_no_revision_to_no_article(_config(url), engine)
    finally:
        engine.dispose()


def test_an_upgrade_that_refuses_a_row_leaves_the_database_as_it_was(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'scratch.sqlite'}"
    engine = groundscribe.db.create_engine(url)
    try:
        _leaves_the_database_as_it_was_when_it_refuses(_config(url), engine)
    finally:
        engine.dispose()


@contextmanager
def _scratch_schema(url: str) -> Iterator[tuple[str, Engine]]:
    """A schema of its own in the PostgreSQL test database, so that the tables the other tests
    use are not touched, and the URL that opens it."""
    name = f"migration_{uuid.uuid4().hex[:12]}"
    admin = groundscribe.db.create_engine(url)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {name}"))
    scratch = make_url(url).update_query_dict({"options": f"-csearch_path={name}"})
    scratch_url = scratch.render_as_string(hide_password=False)
    engine = groundscribe.db.create_engine(scratch_url)
    try:
        yield scratch_url, engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {name} CASCADE"))
        admin.dispose()


def _postgresql_url() -> str:
    return os.environ.get("GROUNDSCRIBE_TEST_DATABASE_URL", "").strip()


def test_postgresql_migrates_a_database_in_use_up_down_and_up_again(postgres_only: None) -> None:
    with _scratch_schema(_postgresql_url()) as (url, engine):
        _round_trip(_config(url), engine)


def test_postgresql_refuses_a_downgrade_that_would_drop_articles(postgres_only: None) -> None:
    with _scratch_schema(_postgresql_url()) as (url, engine):
        _refuses_to_drop_articles(_config(url), engine)


def test_postgresql_gives_the_work_of_a_deleted_article_to_no_article(postgres_only: None) -> None:
    with _scratch_schema(_postgresql_url()) as (url, engine):
        _work_of_a_deleted_article_stays_with_nobody(_config(url), engine)


def test_postgresql_gives_the_work_of_a_project_with_no_revision_to_no_article(
    postgres_only: None,
) -> None:
    with _scratch_schema(_postgresql_url()) as (url, engine):
        _gives_work_of_a_project_with_no_revision_to_no_article(_config(url), engine)


def test_postgresql_leaves_the_database_as_it_was_when_an_upgrade_refuses(
    postgres_only: None,
) -> None:
    with _scratch_schema(_postgresql_url()) as (url, engine):
        _leaves_the_database_as_it_was_when_it_refuses(_config(url), engine)
