"""Deleting the traces of model calls: what goes, what stays, and what is never touched."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from account_helpers import Browser
from groundscribe.app.runtime import Runtime
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Revision
from groundscribe.provenance.enums import OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.prune import delete_unreferenced, unreferenced_blobs
from log_helpers import Captured
from project_helpers import create_project, open_document
from trace_helpers import START, ids_of, listed, read, trace, user_id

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
    project = create_project(writer)["id"]
    trace(runtime, user_id=user_id(writer), project_id=project, retried=True)
    trace(runtime, user_id=user_id(writer), project_id=project, at=START + timedelta(hours=1))
    # Three calls: a request each, and the two answers of the calls that were answered.
    assert _rows(runtime) == (2, 3, 3 + 2 + 2)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime) == (0, 0, 0)
    assert open_document(writer, project)["revision"]["ordinal"] == 1
    assert listed(writer, project) == {"operations": [], "next": None}
    assert listed(writer) == {"operations": [], "next": None}


def test_deleting_a_projects_traces_leaves_the_article_and_every_other_trace_alone(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    project, other = (create_project(writer)["id"] for _ in range(2))
    me = user_id(writer)
    doomed = trace(runtime, user_id=me, project_id=project)
    kept_elsewhere = trace(runtime, user_id=me, project_id=other, at=START + timedelta(minutes=1))
    kept_unplaced = trace(runtime, user_id=me, project_id=None, at=START + timedelta(minutes=2))
    kept_by_another = trace(
        runtime, user_id=user_id(writer2), project_id=None, at=START + timedelta(minutes=3)
    )
    article = open_document(writer, project)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert ids_of(listed(writer)) == [kept_unplaced.operation.id, kept_elsewhere.operation.id]
    assert ids_of(listed(writer2)) == [kept_by_another.operation.id]
    assert read(writer, doomed.operation.id).status_code == 404
    assert open_document(writer, project) == article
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
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project)
    with runtime.transaction() as session:
        revision = session.scalars(select(Revision).where(Revision.project_id == project)).one()
        revision.operation_id = made.operation.id

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    with runtime.read_transaction() as session:
        revision = session.scalars(select(Revision).where(Revision.project_id == project)).one()
        assert revision.operation_id is None
    assert open_document(writer, project)["revision"]["ordinal"] == 1


def test_an_operation_of_a_job_that_is_still_waiting_or_running_is_kept(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    with runtime.transaction() as session:
        queue = JobQueue(session)
        waiting = queue.enqueue(kind="check_claims", user_id=me, project_id=project)
        running = queue.enqueue(kind="draft_article", user_id=me, project_id=project)
        queue.claim(worker_id="w1")
        queue.claim(worker_id="w1")
    live = trace(
        runtime, user_id=me, project_id=project, job_id=running.id, status=OperationStatus.RUNNING
    )
    queued = trace(
        runtime,
        user_id=me,
        project_id=project,
        job_id=waiting.id,
        status=None,
        at=START + timedelta(minutes=1),
    )
    done = trace(runtime, user_id=me, project_id=project, at=START + timedelta(minutes=2))

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert set(ids_of(listed(writer, project))) == {live.operation.id, queued.operation.id}
    assert read(writer, done.operation.id).status_code == 404


def test_an_operation_a_stopped_worker_left_running_is_deleted_with_the_rest(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    with runtime.transaction() as session:
        queue = JobQueue(session)
        ended = queue.enqueue(kind="check_claims", user_id=me, project_id=project)
        queue.claim(worker_id="w1")
        queue.fail(ended.id, worker_id="w1", error_type="Lost", error_message="The worker stopped.")
    trace(runtime, user_id=me, project_id=project, job_id=ended.id, status=None)
    trace(runtime, user_id=me, project_id=project, status=None, at=START + timedelta(minutes=1))
    trace(
        runtime,
        user_id=me,
        project_id=project,
        job_id="gone",
        status=None,
        at=START + timedelta(minutes=2),
    )

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime)[0] == 0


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


def test_every_operation_goes_whatever_their_number(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)["id"]
    recorder = runtime.recorder()
    for _ in range(1201):
        recorder.start_operation(kind="check_claims", user_id=user_id(writer), project_id=project)

    assert writer.delete(f"/projects/{project}/traces").status_code == 204

    assert _rows(runtime)[0] == 0
