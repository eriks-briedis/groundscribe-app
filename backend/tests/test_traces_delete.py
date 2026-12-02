"""Deleting the traces of model calls: what goes, what stays, and what is never touched."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock
from groundscribe.app.runtime import Runtime
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.connection_test import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_MODEL_CALLS,
    MAX_RETRY_PAUSE_SECONDS,
)
from groundscribe.llm.factory import DEFAULT_TIMEOUT_SECONDS as MODEL_TIMEOUT_SECONDS
from groundscribe.llm.protocol import RetryPolicy
from groundscribe.projects.models import Revision
from groundscribe.provenance.enums import InvocationOutcome
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.removal import STALE_AFTER
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.prune import delete_unreferenced, unreferenced_blobs
from log_helpers import Captured
from project_helpers import create_project, open_document
from trace_helpers import START, Ticking, ids_of, listed, read, request, trace, user_id

_RECORDED = (
    ArtifactType.EFFECTIVE_REQUEST,
    ArtifactType.RAW_RESPONSE,
    ArtifactType.PARSED_RESPONSE,
)


def _rows(runtime: Runtime) -> tuple[int, int, int]:
    """How many operations, calls and snapshots of requests and answers there are."""
    with runtime.read_transaction() as session:
        return (
            session.execute(select(func.count()).select_from(Operation)).scalar_one(),
            session.execute(select(func.count()).select_from(ModelInvocation)).scalar_one(),
            session.execute(
                select(func.count())
                .select_from(ArtifactSnapshot)
                .where(ArtifactSnapshot.artifact_type.in_(_RECORDED))
            ).scalar_one(),
        )


def _store(runtime: Runtime) -> BlobStore:
    assert isinstance(runtime.blobs, BlobStore)
    return runtime.blobs


def _blobs(runtime: Runtime) -> set[str]:
    return set(_store(runtime).digests())


def test_deleting_a_projects_traces_removes_its_operations_calls_and_snapshots(
    writer: Browser, runtime: Runtime
) -> None:
    made = create_project(writer)
    project, article = made["id"], made["article"]["id"]
    trace(runtime, user_id=user_id(writer), project_id=project, article_id=article, retried=True)
    trace(
        runtime,
        user_id=user_id(writer),
        project_id=project,
        article_id=article,
        at=START + timedelta(hours=1),
    )
    # Three calls: a request each, and the two answers of the calls that were answered.
    assert _rows(runtime) == (2, 3, 3 + 2 + 2)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime) == (0, 0, 0)
    assert open_document(writer, made)["revision"]["ordinal"] == 1
    assert listed(writer, project) == {"operations": [], "next": None}
    assert listed(writer) == {"operations": [], "next": None}


def test_deleting_a_projects_traces_leaves_the_article_and_every_other_trace_alone(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    made, elsewhere = (create_project(writer) for _ in range(2))
    project, other = made["id"], elsewhere["id"]
    me = user_id(writer)
    doomed = trace(runtime, user_id=me, project_id=project, article_id=made["article"]["id"])
    kept_elsewhere = trace(
        runtime,
        user_id=me,
        project_id=other,
        article_id=elsewhere["article"]["id"],
        at=START + timedelta(minutes=1),
    )
    kept_unplaced = trace(runtime, user_id=me, project_id=None, at=START + timedelta(minutes=2))
    kept_by_another = trace(
        runtime, user_id=user_id(writer2), project_id=None, at=START + timedelta(minutes=3)
    )
    article = open_document(writer, made)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert ids_of(listed(writer)) == [kept_unplaced.operation.id, kept_elsewhere.operation.id]
    assert ids_of(listed(writer2)) == [kept_by_another.operation.id]
    assert read(writer, doomed.operation.id).status_code == 404
    assert open_document(writer, made) == article
    assert read(writer, kept_elsewhere.operation.id, kept_elsewhere.calls[0].id).status_code == 200


def test_deleting_traces_answers_204_when_there_are_none(writer: Browser) -> None:
    project = create_project(writer)["id"]

    assert writer.delete(f"/projects/{project}/traces").status_code == 204
    assert writer.delete(f"/projects/{project}/traces").status_code == 204
    assert writer.delete("/settings/traces").status_code == 204


def test_the_stored_bytes_stay_until_a_prune_and_a_prune_keeps_what_another_row_still_names(
    writer: Browser, runtime: Runtime
) -> None:
    project, other = (create_project(writer)["id"] for _ in range(2))
    me = user_id(writer)
    # The same words are sent from both, so the one blob of the request is shared.
    trace(runtime, user_id=me, project_id=project, prompt="Shared words.")
    trace(
        runtime, user_id=me, project_id=project, prompt="Only here.", at=START + timedelta(hours=1)
    )
    kept = trace(runtime, user_id=me, project_id=other, prompt="Shared words.", at=START)
    held = _blobs(runtime)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _blobs(runtime) == held
    later = datetime.now(UTC) + timedelta(hours=2)
    with runtime.read_transaction() as session:
        found = unreferenced_blobs(session, _store(runtime), now=later)
    assert delete_unreferenced(_store(runtime), found, now=later) == len(found)
    assert 0 < len(found) < len(held)
    shown = read(writer, kept.operation.id, kept.calls[0].id).json()
    assert shown["request"]["rendered_prompt"] == "Shared words."
    assert shown["raw_response"] is not None


def test_a_revision_that_names_a_deleted_operation_stays_and_forgets_the_name(
    writer: Browser, runtime: Runtime
) -> None:
    created = create_project(writer)
    project, article = created["id"], created["article"]["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project, article_id=article)
    with runtime.transaction() as session:
        revision = session.scalars(select(Revision).where(Revision.article_id == article)).one()
        revision.operation_id = made.operation.id

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    with runtime.read_transaction() as session:
        revision = session.scalars(select(Revision).where(Revision.article_id == article)).one()
        assert revision.operation_id is None
    assert open_document(writer, created)["revision"]["ordinal"] == 1


def _running_since(runtime: Runtime, user: str, project: str | None, **ago: float) -> Operation:
    """An operation still marked as running that began ``ago`` before the runtime's clock."""
    recorder = ProvenanceRecorder(
        runtime.transaction, runtime.blobs, clock=Ticking(runtime.clock() - timedelta(**ago))
    )
    return recorder.start_operation(kind="check_claims", user_id=user, project_id=project)


def _calling(runtime: Runtime, operation: Operation, **ago: float) -> None:
    """A call recorded under the operation ``ago`` before the runtime's clock."""
    ProvenanceRecorder(
        runtime.transaction, runtime.blobs, clock=Ticking(runtime.clock() - timedelta(**ago))
    ).record_model_invocation(
        operation,
        request=request(),
        api_type="openai_compatible",
        model="example-model",
        outcome=InvocationOutcome.ACCEPTED,
    )


def test_an_operation_that_may_still_be_written_to_is_kept_and_its_writer_is_not_hurt(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    with runtime.transaction() as session:
        queue = JobQueue(session)
        cancelled = queue.enqueue(kind="draft_article", user_id=me, project_id=project)
        queue.cancel(cancelled)
    # A connection test in flight: no job, and no call yet.
    testing = _running_since(runtime, me, None, seconds=30)
    # A job that was cancelled a moment ago and whose handler is still on its last call.
    stopped = _running_since(runtime, me, project, minutes=2)
    # One that began long ago and has been busy since.
    busy = _running_since(runtime, me, project, seconds=STALE_AFTER.total_seconds() + 600)
    _calling(runtime, busy, seconds=20)
    # And one that began long ago and has been silent since: that one is deleted.
    _running_since(runtime, me, project, seconds=STALE_AFTER.total_seconds() + 600)
    with runtime.transaction() as session:
        session.get_one(Operation, stopped.id).job_id = cancelled.id

    assert writer.delete("/settings/traces").status_code == 204
    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert set(ids_of(listed(writer))) == {testing.id, stopped.id, busy.id}
    # What they were doing goes on without an error, and they end as they would have.
    recorder = runtime.recorder()
    for operation in (testing, stopped, busy):
        _calling(runtime, operation, seconds=0)
        recorder.finish_operation(operation)
    assert [found["status"] for found in listed(writer)["operations"]] == ["succeeded"] * 3


def test_an_operation_a_stopped_worker_left_running_is_deleted_with_the_rest(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    with runtime.transaction() as session:
        queue = JobQueue(session)
        waiting = queue.enqueue(kind="check_claims", user_id=me, project_id=project)
    long_ago = STALE_AFTER.total_seconds() + 10
    for job_id in (None, waiting.id, "gone"):
        made = _running_since(runtime, me, project, seconds=long_ago)
        _calling(runtime, made, seconds=long_ago + 10)
        with runtime.transaction() as session:
            session.get_one(Operation, made.id).job_id = job_id

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime)[0] == 0


def test_an_operation_goes_once_it_has_been_silent_for_longer_than_a_call_can_take(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = create_project(writer)["id"]
    quiet = _running_since(runtime, user_id(writer), project, seconds=60)
    assert writer.delete(f"/projects/{project}/traces").status_code == 204
    assert ids_of(listed(writer, project)) == [quiet.id]

    clock.advance(seconds=STALE_AFTER.total_seconds() - 60)
    assert writer.delete(f"/projects/{project}/traces").status_code == 204
    assert ids_of(listed(writer, project)) == [quiet.id]

    clock.advance(seconds=61)
    assert writer.delete(f"/projects/{project}/traces").status_code == 204
    assert listed(writer, project)["operations"] == []


def test_the_stale_threshold_is_longer_than_a_call_or_a_connection_test_can_be_silent() -> None:
    """The threshold is derived from the timeouts, and is longer than either can be silent."""
    worst_test = MAX_MODEL_CALLS * (DEFAULT_TIMEOUT_SECONDS + MAX_RETRY_PAUSE_SECONDS)
    one_call = MODEL_TIMEOUT_SECONDS * 2 + RetryPolicy().max_backoff_seconds

    assert STALE_AFTER.total_seconds() >= max(worst_test, one_call)


def test_a_deleted_projects_traces_stay_under_settings_until_the_user_deletes_them(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    orphaned = trace(runtime, user_id=me, project_id=project)
    unplaced = trace(runtime, user_id=me, project_id=None, at=START + timedelta(minutes=1))
    theirs = trace(runtime, user_id=user_id(writer2), project_id=None)
    assert writer.delete(f"/projects/{project}").status_code == 204

    assert listed(writer)["operations"][1]["project_id"] is None
    assert set(ids_of(listed(writer))) == {orphaned.operation.id, unplaced.operation.id}

    assert writer.delete("/settings/traces").status_code == 204

    assert listed(writer)["operations"] == []
    assert ids_of(listed(writer2)) == [theirs.operation.id]
    assert _rows(runtime)[0] == 1


def test_nobody_else_deletes_a_projects_traces(
    admin: Browser, writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project)

    for browser in (admin, writer2):
        assert browser.delete(f"/projects/{project}/traces").status_code == 404
    assert read(writer, made.operation.id).status_code == 200


def test_deleting_traces_is_logged_with_how_many_operations_went(
    writer: Browser, runtime: Runtime, captured: Captured
) -> None:
    project = create_project(writer)["id"]
    trace(runtime, user_id=user_id(writer), project_id=project)

    writer.delete(f"/projects/{project}/traces")

    (line,) = [line for line in captured.lines() if line["event"] == "traces.deleted"]
    assert (line["operations"], line["project_id"], line["user_id"]) == (
        1,
        project,
        user_id(writer),
    )


def test_every_operation_goes_whatever_their_number(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    project = create_project(writer)["id"]
    recorder = ProvenanceRecorder(runtime.transaction, runtime.blobs, clock=runtime.clock)
    for _ in range(1201):
        recorder.start_operation(kind="check_claims", user_id=user_id(writer), project_id=project)
    clock.advance(seconds=STALE_AFTER.total_seconds() + 1)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime)[0] == 0
