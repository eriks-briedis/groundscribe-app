"""The job that reads a source: what it writes, what it survives, and what it never holds."""

from __future__ import annotations

import asyncio
import threading
from typing import Any

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.engine import Engine

from account_helpers import Browser, SteppedClock
from groundscribe.app import bootstrap
from groundscribe.app.runtime import Runtime
from groundscribe.db import create_engine
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job, JobEvent
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import Worker
from groundscribe.projects.models import Project
from groundscribe.sources.extract.deadline import Deadline
from groundscribe.sources.extract.result import Extraction
from groundscribe.sources.extraction_job import fail_extraction
from groundscribe.sources.formats import extract as real_extract
from groundscribe.sources.library import SourceLibrary
from groundscribe.sources.models import Source, SourceRevision, SourceSegment
from groundscribe.sources.reading import SourceReader
from job_helpers import transactions
from log_helpers import Captured
from project_helpers import create_project
from source_helpers import (
    encrypted,
    extraction_worker,
    pdf,
    replace,
    segments,
    sources,
    uploaded,
)

NOTES = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n\nOld index: 7 of 10.\n"


def _revision(runtime: Runtime, source_id: str, ordinal: int = 1) -> SourceRevision:
    with runtime.read_transaction() as session:
        return session.scalars(
            select(SourceRevision).where(
                SourceRevision.source_id == source_id, SourceRevision.ordinal == ordinal
            )
        ).one()


def _job(runtime: Runtime, job_id: str) -> Job:
    with runtime.read_transaction() as session:
        return session.get_one(Job, job_id)


def _events(runtime: Runtime, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    with runtime.read_transaction() as session:
        rows = session.scalars(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.sequence)
        )
        return [(row.type, row.payload) for row in rows]


def _count(runtime: Runtime, model: type) -> int:
    with runtime.read_transaction() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


async def _run(runtime: Runtime) -> None:
    await extraction_worker(runtime).run_until_idle()


# ---------------------------------------------------------------- what it writes


async def test_a_revision_goes_from_processing_to_ready_with_its_segments_written(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    before = _revision(runtime, added["id"])
    assert (before.status.value, before.segment_count, before.extracted_at) == (
        "processing",
        0,
        None,
    )

    await _run(runtime)

    after = _revision(runtime, added["id"])
    assert after.status.value == "ready"
    assert (after.status_detail, after.locator_kind.value, after.job_id) == (None, "line", None)
    assert (after.segment_count, after.char_count) == (3, len(NOTES))
    assert after.extracted_at is not None
    with runtime.read_transaction() as session:
        rows = session.scalars(
            select(SourceSegment)
            .where(SourceSegment.revision_id == after.id)
            .order_by(SourceSegment.ordinal)
        ).all()
        text = SourceReader(session, runtime.blobs).text(after)
    assert [(row.ordinal, row.kind.value) for row in rows] == [
        (0, "heading"),
        (1, "paragraph"),
        (2, "paragraph"),
    ]
    assert text == NOTES
    assert all(text[row.char_start : row.char_end] == row.text for row in rows)
    assert [row.locator for row in rows][1] == {"line_start": 3, "line_end": 3}
    assert len({row.text_hash for row in rows}) == 3


async def test_the_job_is_the_owners_and_the_projects_and_is_named_by_its_revision(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    revision = _revision(runtime, added["id"])
    job = _job(runtime, revision.job_id or "")
    me = writer.user()
    assert me is not None

    assert (job.kind, job.payload, job.dedupe_key) == (
        "extract_source",
        {"source_revision_id": revision.id},
        f"extract:{revision.id}",
    )
    assert (job.user_id, job.project_id, job.status) == (me["id"], project["id"], JobStatus.PENDING)

    await _run(runtime)

    done = _job(runtime, job.id)
    assert (done.status, done.result) == (JobStatus.SUCCEEDED, {"status": "ready"})


async def test_the_job_announces_when_it_starts_and_how_it_ended(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""

    await _run(runtime)

    assert [name for name, _ in _events(runtime, job_id)] == [
        "job.claimed",
        "source.extracting",
        "source.extracted",
        "job.completed",
    ]
    assert _events(runtime, job_id)[2][1] == {"status": "ready"}
    followed = writer.get(f"/jobs/{job_id}/events")
    assert "source.extracted" in followed.text


@pytest.mark.parametrize(
    ("name", "data", "detail"),
    [
        ("whiteboard-photo.png", b"\x89PNG", "This kind of file cannot be read as text."),
        ("empty.txt", b"", "This file is empty."),
        ("results.txt", bytes(range(128, 256)), "This file is not text that could be read."),
        ("scan.pdf", pdf(""), "No text was found in this PDF. It may be a scan."),
        ("locked.pdf", encrypted(pdf("Secret."), "pw"), "This PDF is password-protected."),
        ("old-draft.docx", b"not a zip", "This file is named like a Word document"),
    ],
)
async def test_a_file_that_cannot_be_read_is_kept_and_says_why(
    writer: Browser, runtime: Runtime, name: str, data: bytes, detail: str
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], name, data)

    await _run(runtime)

    revision = _revision(runtime, added["id"])
    assert revision.status.value == "unreadable"
    assert (revision.status_detail or "").startswith(detail)
    assert (revision.locator_kind.value, revision.segment_count, revision.char_count) == (
        "none",
        0,
        0,
    )
    assert (revision.job_id, revision.text_snapshot_id) == (None, None)
    assert revision.extracted_at is not None
    assert _count(runtime, SourceSegment) == 0


async def test_a_file_read_only_in_part_is_ready_and_says_what_was_left(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.sources.formats.MAX_EXTRACTED_CHARS", 20)
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())

    await _run(runtime)

    revision = _revision(runtime, added["id"])
    assert revision.status.value == "ready"
    assert revision.status_detail == "The rest of the text was not read because it is too long."
    assert revision.segment_count == 1


async def test_a_file_that_takes_too_long_to_read_is_unreadable_and_the_job_completes(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.sources.formats.Deadline", lambda: Deadline(-1))
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""

    await _run(runtime)

    revision = _revision(runtime, added["id"])
    assert (revision.status.value, revision.status_detail) == (
        "unreadable",
        "The file took too long to read.",
    )
    assert _job(runtime, job_id).status is JobStatus.SUCCEEDED


# ---------------------------------------------------------------- what it survives


async def test_a_reader_that_breaks_marks_the_file_failed_and_the_job_still_completes(
    writer: Browser,
    runtime: Runtime,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def explode(_name: str, _data: bytes) -> Extraction:
        raise RuntimeError("parser fault")

    monkeypatch.setattr("groundscribe.sources.extraction_job.extract", explode)
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"Suite: private-figures.")
    job_id = _revision(runtime, added["id"]).job_id or ""

    await _run(runtime)

    revision = _revision(runtime, added["id"])
    assert (revision.status.value, revision.status_detail) == (
        "failed",
        "The file could not be processed.",
    )
    assert _job(runtime, job_id).status is JobStatus.SUCCEEDED
    assert _events(runtime, job_id)[-2:] == [
        ("source.extracted", {"status": "failed"}),
        ("job.completed", {"result": {"status": "failed"}}),
    ]
    (failure,) = [line for line in captured.lines() if line["event"] == "source.extraction_failed"]
    assert failure["job_id"] == job_id
    assert "parser fault" in failure["traceback"]
    assert "private-figures" not in captured.received()


async def test_a_file_that_failed_can_be_read_again_once_the_fault_is_gone(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(_name: str, _data: bytes) -> Extraction:
        raise RuntimeError("parser fault")

    with monkeypatch.context() as broken:
        broken.setattr("groundscribe.sources.extraction_job.extract", explode)
        project = create_project(writer)
        added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
        await _run(runtime)
    assert _revision(runtime, added["id"]).status.value == "failed"

    retried = writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry")
    await _run(runtime)

    assert retried.status_code == 200
    assert retried.json()["revision"]["status"] == "processing"
    assert _revision(runtime, added["id"]).status.value == "ready"
    assert _revision(runtime, added["id"]).segment_count == 3


async def test_a_source_deleted_while_it_is_being_read_is_dropped_without_a_trace(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""

    def extract_then_lose_the_source(name: str, data: bytes) -> Extraction:
        with runtime.transaction() as session:
            source = session.get_one(Source, added["id"])
            SourceLibrary(session, runtime.blobs, clock=runtime.clock).delete(
                session.get_one(Project, source.project_id), source
            )
        return real_extract(name, data)

    monkeypatch.setattr("groundscribe.sources.extraction_job.extract", extract_then_lose_the_source)

    await _run(runtime)

    assert (_count(runtime, Source), _count(runtime, SourceRevision)) == (0, 0)
    assert _count(runtime, SourceSegment) == 0
    done = _job(runtime, job_id)
    assert (done.status, done.result) == (JobStatus.SUCCEEDED, {"discarded": True})
    assert "source.extracted" not in [name for name, _ in _events(runtime, job_id)]


async def test_a_job_for_a_revision_that_is_already_read_changes_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    await _run(runtime)
    revision = _revision(runtime, added["id"])
    with runtime.transaction() as session:
        again = JobQueue(session).enqueue(
            kind="extract_source", payload={"source_revision_id": revision.id}
        )

    await _run(runtime)

    assert _job(runtime, again.id).result == {"discarded": True}
    assert _count(runtime, SourceSegment) == 3
    assert _revision(runtime, added["id"]).extracted_at == revision.extracted_at


async def test_a_job_for_a_revision_that_never_existed_is_dropped(runtime: Runtime) -> None:
    with runtime.transaction() as session:
        job = JobQueue(session).enqueue(
            kind="extract_source", payload={"source_revision_id": "no-such-revision"}
        )

    await _run(runtime)

    assert _job(runtime, job.id).result == {"discarded": True}


# ---------------------------------------------------------------- what it never holds


async def test_no_transaction_is_held_and_the_loop_is_free_while_a_file_is_read(
    writer: Browser,
    runtime: Runtime,
    file_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Parsing is CPU work: in a thread of its own, and with no write lock held.

    While the reader runs, a second engine (a second process, as far as SQLite
    can tell) takes the write lock and commits. Were the job holding a
    transaction across the parse, that write would wait out the busy timeout.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    loop_thread = threading.get_ident()
    seen: dict[str, Any] = {}

    def extract_while_another_process_writes(name: str, data: bytes) -> Extraction:
        seen["thread"] = threading.get_ident()
        with transactions(other_process)() as session:
            seen["job"] = JobQueue(session).enqueue(kind="autosave").id
        return real_extract(name, data)

    monkeypatch.setattr(
        "groundscribe.sources.extraction_job.extract", extract_while_another_process_writes
    )
    project = create_project(writer)
    uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())

    await asyncio.wait_for(extraction_worker(runtime).run_once(), timeout=10)
    other_process.dispose()

    assert seen["thread"] != loop_thread
    assert _job(runtime, seen["job"]).status is JobStatus.PENDING
    assert sources(writer, project["id"])[0]["revision"]["status"] == "ready"


# ---------------------------------------------------------------- a job that fails for good

TRY_AGAIN = "The file could not be processed. Try again."


def _break_writing(monkeypatch: pytest.MonkeyPatch) -> None:
    def fall_over(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("the database fell over")

    monkeypatch.setattr("groundscribe.sources.extraction_job._record", fall_over)


async def test_a_revision_whose_job_fails_on_every_attempt_is_failed_and_can_be_retried(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""
    with monkeypatch.context() as broken:
        _break_writing(broken)
        await _run(runtime)

    revision = _revision(runtime, added["id"])
    assert _job(runtime, job_id).status is JobStatus.FAILED
    assert (revision.status.value, revision.status_detail, revision.job_id) == (
        "failed",
        TRY_AGAIN,
        None,
    )
    retried = writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry")
    await _run(runtime)
    assert retried.status_code == 200
    assert _revision(runtime, added["id"]).status.value == "ready"


async def test_a_revision_stays_processing_while_its_job_has_attempts_left(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""
    _break_writing(monkeypatch)

    await extraction_worker(runtime).run_once()

    assert _job(runtime, job_id).status is JobStatus.PENDING
    assert _revision(runtime, added["id"]).status.value == "processing"


async def test_a_revision_whose_worker_vanished_on_the_last_attempt_is_failed(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""
    worker = extraction_worker(runtime, clock=clock)
    for _ in range(3):
        with runtime.transaction() as session:
            JobQueue(session, clock=clock).claim(worker_id="dead-worker")
        clock.advance(hours=1)
        worker.recover()

    assert _job(runtime, job_id).status is JobStatus.FAILED
    revision = _revision(runtime, added["id"])
    assert (revision.status.value, revision.status_detail, revision.job_id) == (
        "failed",
        TRY_AGAIN,
        None,
    )


async def test_a_failed_job_does_not_touch_a_revision_that_has_a_newer_job(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    first_job = _revision(runtime, added["id"]).job_id or ""
    with runtime.transaction() as session:
        session.get_one(SourceRevision, _revision(runtime, added["id"]).id).job_id = "newer-job"
    _break_writing(monkeypatch)

    await _run(runtime)

    assert _job(runtime, first_job).status is JobStatus.FAILED
    revision = _revision(runtime, added["id"])
    assert (revision.status.value, revision.job_id) == ("processing", "newer-job")


# ---------------------------------------------------------------- retrying


async def test_a_file_that_could_not_be_read_can_be_tried_again(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    first_job = _revision(runtime, added["id"]).job_id
    await _run(runtime)
    url = f"/projects/{project['id']}/sources/{added['id']}/retry"

    retried = writer.post(url)

    assert retried.status_code == 200
    revision = retried.json()["revision"]
    assert (revision["status"], revision["status_detail"]) == ("processing", None)
    assert revision["job_id"] not in (None, first_job)
    assert writer.get(f"/jobs/{revision['job_id']}").json()["status"] == "pending"
    await _run(runtime)
    assert sources(writer, project["id"])[0]["revision"]["status"] == "unreadable"


async def test_a_file_that_was_read_or_is_being_read_is_not_retried(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    url = f"/projects/{project['id']}/sources/{added['id']}/retry"

    while_waiting = writer.post(url)
    await _run(runtime)
    once_read = writer.post(url)

    assert (while_waiting.status_code, while_waiting.json()) == (
        409,
        {"detail": "This source is still being read."},
    )
    assert (once_read.status_code, once_read.json()) == (
        409,
        {"detail": "This source has been read. There is nothing to retry."},
    )
    assert _count(runtime, Job) == 1


async def test_a_revision_stuck_processing_behind_a_finished_job_is_retried(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""
    with runtime.transaction() as session:
        job = session.get_one(Job, job_id)
        job.status, job.active_key = JobStatus.FAILED, None

    retried = writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry")
    await _run(runtime)

    assert retried.status_code == 200
    assert retried.json()["revision"]["job_id"] != job_id
    assert _revision(runtime, added["id"]).status.value == "ready"


async def test_a_revision_stuck_processing_whose_job_is_gone_is_retried(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    job_id = _revision(runtime, added["id"]).job_id or ""
    with runtime.transaction() as session:
        session.execute(delete(JobEvent).where(JobEvent.job_id == job_id))
        session.execute(delete(Job).where(Job.id == job_id))

    retried = writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry")
    await _run(runtime)

    assert retried.status_code == 200
    assert _revision(runtime, added["id"]).status.value == "ready"


async def test_only_the_current_revision_is_retried(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    replace(writer, project["id"], added["id"], "eval-run-notes.md", NOTES.encode())
    await _run(runtime)

    response = writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry")

    assert response.status_code == 409
    assert segments(writer, project["id"], added["id"], ordinal=2)["total"] == 3


# ---------------------------------------------------------------- registered with the process


async def test_the_process_runs_the_job_against_its_own_storage(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bootstrap, "build_runtime", lambda: runtime)
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", NOTES.encode())
    await Worker(
        transaction=runtime.transaction,
        handlers=bootstrap.JOB_HANDLERS,
        on_failed=bootstrap.JOB_FAILURE_HOOKS,
    ).run_until_idle()

    assert _revision(runtime, added["id"]).status.value == "ready"


def test_the_process_registers_the_hook_that_fails_a_revision_with_its_job() -> None:
    assert {"extract_source": fail_extraction} == bootstrap.JOB_FAILURE_HOOKS
