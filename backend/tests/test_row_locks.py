"""Row locks taken only to serialise work are the weak kind, and are taken in one order, so they
cannot deadlock one another."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator

import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import ORMExecuteState, Session

from account_helpers import Browser
from checking_helpers import ask
from claim_helpers import Article, article, passage
from connection_helpers import saved
from groundscribe.accounts.errors import NotFound
from groundscribe.app.runtime import Runtime
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.db import lock_row
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.articles import ArticleLibrary
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article as ArticleRow
from groundscribe.projects.models import Project
from groundscribe.projects.revisions import RevisionLog
from trace_helpers import user_id

#: What a lock asks for: whether it leaves the row's key free, and whether it is only a read lock.
NO_KEY_UPDATE = (True, False)


@pytest.fixture
def row_locks() -> Iterator[list[tuple[bool, bool]]]:
    """What every statement that asks for a row lock asks for, in the order they ran."""
    asked: list[tuple[bool, bool]] = []

    def watch(execution: ORMExecuteState) -> None:
        lock = getattr(execution.statement, "_for_update_arg", None)
        if lock is not None:
            asked.append((lock.key_share, lock.read))

    event.listen(Session, "do_orm_execute", watch)
    try:
        yield asked
    finally:
        event.remove(Session, "do_orm_execute", watch)


def test_the_lock_asked_for_is_for_no_key_update_on_postgresql() -> None:
    postgresql = make_url("postgresql+psycopg://").get_dialect()()
    sql = str(select(Project).with_for_update(key_share=True).compile(dialect=postgresql))

    assert sql.endswith("FOR NO KEY UPDATE")


def test_the_article_lock_leaves_the_rows_that_point_at_the_article_free(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    run = Article(writer, runtime, article())
    row_locks.clear()

    with runtime.transaction() as session:
        ClaimLedger(session).lock(session.get_one(ArticleRow, run.id))

    # The project's row and the article's.
    assert row_locks == [NO_KEY_UPDATE, NO_KEY_UPDATE]


@pytest.fixture
def locked_tables() -> Iterator[list[type]]:
    """The class of each row that a statement asked to lock, in the order they ran."""
    asked: list[type] = []

    def watch(execution: ORMExecuteState) -> None:
        if getattr(execution.statement, "_for_update_arg", None) is not None:
            asked.append(execution.all_mappers[0].class_)

    event.listen(Session, "do_orm_execute", watch)
    try:
        yield asked
    finally:
        event.remove(Session, "do_orm_execute", watch)


def test_the_lock_of_an_article_takes_its_projects_row_first(
    writer: Browser, runtime: Runtime, locked_tables: list[type]
) -> None:
    run = Article(writer, runtime, article())
    locked_tables.clear()

    with runtime.transaction() as session:
        ClaimLedger(session).lock(session.get_one(ArticleRow, run.id))

    assert locked_tables == [Project, ArticleRow]


def test_changing_a_source_locks_the_project_and_every_article_in_it_not_only_those_linked(
    writer: Browser, runtime: Runtime, locked_tables: list[type]
) -> None:
    linked = Article(writer, runtime, article())
    Article(writer, runtime, beside=linked)
    found = linked.add_source()
    assert linked.attach(**passage(found, 1)).status_code == 201
    locked_tables.clear()

    writer.patch(f"/projects/{linked.project_id}/sources/{found['id']}", json={"role": "draft"})

    assert locked_tables[:3] == [Project, ArticleRow, ArticleRow]


def test_locking_a_row_another_transaction_deleted_is_not_found(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())

    with runtime.transaction() as session:
        found = session.get_one(ArticleRow, run.id)
        session.execute(
            delete(ArticleRow)
            .where(ArticleRow.id == run.id)
            .execution_options(synchronize_session=False)
        )
        with pytest.raises(NotFound):
            lock_row(session, found)


def test_every_lock_taken_to_serialise_work_is_for_no_key_update(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    run = Article(writer, runtime, article())
    found = run.add_source()
    run.save(article("6 of 10 tests passed, as before"))
    assert run.attach(**passage(found, 1)).status_code == 201
    run.replace_source(found, b"# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n")
    patched = writer.patch(
        f"/projects/{run.project_id}/sources/{found['id']}", json={"role": "draft"}
    )
    assert patched.status_code == 200

    # A save, a link, a replacement with its reading, and a change of role each lock a row.
    assert len(row_locks) >= 5
    assert set(row_locks) == {NO_KEY_UPDATE}


def test_asking_for_a_check_takes_the_article_lock_so_two_requests_at_once_are_not_both_new(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())
    row_locks.clear()

    first = ask(run).json()["job_id"]

    assert row_locks == [NO_KEY_UPDATE, NO_KEY_UPDATE]
    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")
    # The request that arrives while it runs is answered with it.
    assert ask(run).json()["job_id"] == first


def test_a_writer_of_an_article_waits_for_its_project_without_holding_the_article(
    writer: Browser, runtime: Runtime, postgres_only: None
) -> None:
    """A deletion that holds the project must be able to take the article while a save waits.

    The save used to take the article's row and then wait for the project's, which the
    deletion held while it waited for the article's: PostgreSQL ended one of them with a
    deadlock.
    """
    run = Article(writer, runtime, article())
    waiting: list[BaseException | None] = []

    def save() -> None:
        try:
            with runtime.transaction() as session:
                session.execute(text("SET LOCAL lock_timeout = '10s'"))
                lock_article(session, session.get_one(ArticleRow, run.id))
            waiting.append(None)
        except BaseException as refusal:
            waiting.append(refusal)

    with runtime.transaction() as deletion:
        deletion.execute(text("SET LOCAL lock_timeout = '10s'"))
        lock_row(deletion, deletion.get_one(Project, run.project_id))
        thread = threading.Thread(target=save)
        thread.start()
        deadline = time.monotonic() + 10
        while not deletion.execute(
            text("SELECT count(*) FROM pg_locks WHERE NOT granted")
        ).scalar():
            assert time.monotonic() < deadline, "the save never waited for the project"
            time.sleep(0.05)

        # Taking the article's row now cannot wait for the save, which has not taken it.
        deletion.execute(
            select(ArticleRow.id)
            .where(ArticleRow.id == run.id)
            .with_for_update(key_share=True, nowait=True)
        )
        deletion.execute(delete(Project).where(Project.id == run.project_id))

    thread.join(timeout=30)
    assert not thread.is_alive()
    assert len(waiting) == 1 and isinstance(waiting[0], NotFound)


def test_deleting_an_article_waits_for_a_request_that_is_asking_for_work_and_cancels_it(
    writer: Browser, runtime: Runtime, postgres_only: None
) -> None:
    run = Article(writer, runtime, article())
    me = user_id(writer)

    def delete() -> None:
        with runtime.transaction() as session:
            session.execute(text("SET LOCAL lock_timeout = '10s'"))
            library = ArticleLibrary(
                session, RevisionLog(session, runtime.blobs), clock=runtime.clock
            )
            library.delete(session.get_one(ArticleRow, run.id))

    with runtime.transaction() as asking:
        asking.execute(text("SET LOCAL lock_timeout = '10s'"))
        lock_article(asking, asking.get_one(ArticleRow, run.id))
        thread = threading.Thread(target=delete)
        thread.start()
        deadline = time.monotonic() + 10
        while not asking.execute(text("SELECT count(*) FROM pg_locks WHERE NOT granted")).scalar():
            assert time.monotonic() < deadline, "the deletion never waited for the article"
            time.sleep(0.05)
        job_id = (
            JobQueue(asking)
            .enqueue(kind="check_claims", user_id=me, project_id=run.project_id, article_id=run.id)
            .id
        )

    thread.join(timeout=30)
    assert not thread.is_alive()
    with runtime.read_transaction() as session:
        job = session.get_one(Job, job_id)
    assert (job.status, job.article_id) == (JobStatus.CANCELLED, None)
