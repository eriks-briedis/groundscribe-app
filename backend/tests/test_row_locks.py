"""Row locks taken only to serialise work are the weak kind, so they cannot deadlock one another."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import ORMExecuteState, Session

from account_helpers import Browser
from checking_helpers import ask
from claim_helpers import Article, article, passage
from connection_helpers import saved
from groundscribe.app.runtime import Runtime
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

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


def test_the_project_lock_leaves_the_rows_that_point_at_the_project_free(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    run = Article(writer, runtime, article())

    with runtime.transaction() as session:
        ClaimLedger(session).lock(session.get_one(Project, run.id))

    assert row_locks == [NO_KEY_UPDATE]


def test_every_lock_taken_to_serialise_work_is_for_no_key_update(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    run = Article(writer, runtime, article())
    found = run.add_source()
    run.save(article("6 of 10 tests passed, as before"))
    assert run.attach(**passage(found, 1)).status_code == 201
    run.replace_source(found, b"# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n")
    patched = writer.patch(f"/projects/{run.id}/sources/{found['id']}", json={"role": "draft"})
    assert patched.status_code == 200

    # A save, a link, a replacement with its reading, and a change of role each lock a row.
    assert len(row_locks) >= 5
    assert set(row_locks) == {NO_KEY_UPDATE}


def test_asking_for_a_check_takes_the_project_lock_so_two_requests_at_once_are_not_both_new(
    writer: Browser, runtime: Runtime, row_locks: list[tuple[bool, bool]]
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())
    row_locks.clear()

    first = ask(run).json()["job_id"]

    assert row_locks == [NO_KEY_UPDATE]
    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")
    # The request that arrives while it runs is answered with it.
    assert ask(run).json()["job_id"] == first
