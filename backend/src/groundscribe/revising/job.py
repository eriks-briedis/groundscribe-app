"""The ``revise_article`` job: orchestration only.

It reads everything in one short transaction, then makes one model call with no
transaction open, passing its text on as events while it arrives, and records the
revision in a second short one. The article is not written anywhere: the result is the
revised Markdown, which waits for the writer's decision (:mod:`groundscribe.revising.waiting`),
and the web app puts it into the editor if it is accepted. What each step does is in the
module named after it.
"""

from __future__ import annotations

import asyncio

from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import KeyUnreadable, NoModelConnection
from groundscribe.connections.targets import PreparedModel
from groundscribe.jobs.pacing import Deltas, throttled
from groundscribe.jobs.stopped import CANCELLED
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationCancelled, GenerationFailed
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.provenance import models
from groundscribe.revising.apply import record
from groundscribe.revising.errors import NOTES_CHANGED, RevisionStopped
from groundscribe.revising.material import Material, prepare
from groundscribe.revising.request import RevisionRequest
from groundscribe.revising.snapshot import Snapshot, take_snapshot
from groundscribe.revising.verify import verify
from groundscribe.revising.waiting import REVISE_ARTICLE
from groundscribe.revising.writer import Answer, write_revision

_log = event_logger(__name__)


async def revise_article(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Write the revision of the article that the job's payload asks for.

    Raises :class:`~groundscribe.revising.errors.RevisionStopped`, with a sentence for the
    writer, when the revision cannot be written: the model endpoint fails, the connection is
    gone or unusable, the article is too long, the model changes nothing, a note changed while
    the model wrote, or something nobody foresaw broke. A job that was cancelled stops reading
    the model's answer at its next piece, says nothing more, and returns
    ``{"cancelled": True}``, which the worker discards because the job is no longer its to
    finish.
    """
    request = RevisionRequest.from_payload(context.job.payload)
    try:
        return await _run(context, runtime, request)
    except (RevisionStopped, asyncio.CancelledError):
        raise
    except Exception as exc:
        # The writer is told to try again; the log keeps what it was.
        job = context.job
        _log.error(
            "revision.failed_unexpectedly",
            Correlation(
                user_id=job.user_id,
                project_id=job.project_id,
                article_id=job.article_id,
                job_id=job.id,
            ),
            error_type=type(exc).__name__,
            exception=exc,
        )
        raise RevisionStopped.unexpected() from exc


async def _run(context: JobContext, runtime: Runtime, request: RevisionRequest) -> JobOutcome:
    try:
        snapshot = await asyncio.to_thread(_snapshot, context, runtime, request)
    except (NoModelConnection, KeyUnreadable) as refusal:
        raise RevisionStopped.because(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    if len(snapshot.notes) != len(request.comment_ids):
        raise RevisionStopped.because(NOTES_CHANGED)
    # In a thread: writing the article as Markdown and ranking every passage of every source
    # is work for the processor.
    material = await asyncio.to_thread(prepare, snapshot)
    try:
        # After the snapshot's transaction has ended: under a public-only policy this
        # resolves the endpoint's host name, which can take as long as the network does.
        model = await asyncio.to_thread(snapshot.connection.prepare, runtime)
    except EndpointValidationError as refusal:
        raise RevisionStopped.because(str(refusal)) from refusal

    answer = await _ask(context, runtime, snapshot, model, material)
    if answer is None:
        return JobOutcome(result={"cancelled": True})
    revision = verify(answer, material)
    with context.transaction() as session:
        result = record(
            session,
            snapshot,
            job_id=context.job.id,
            revision=revision,
            material=material,
            now=runtime.clock(),
        )
    if result is None:
        return JobOutcome(result={"discarded": True})
    context.emit(
        "revision.done",
        {
            "words": result["words"],
            "sources_used": result["sources_used"],
            "sources_cut": result["sources_cut"],
        },
    )
    return JobOutcome(result=result)


async def _ask(
    context: JobContext,
    runtime: Runtime,
    snapshot: Snapshot,
    model: PreparedModel,
    material: Material,
) -> Answer | None:
    """The model's answer, or ``None`` when the writer stopped the run while it wrote.

    The provenance operation of the call ends as it ends, whatever ends the job.
    """
    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=REVISE_ARTICLE,
        user_id=snapshot.user_id,
        project_id=snapshot.project_id,
        article_id=snapshot.article_id,
        job_id=context.job.id,
    )
    failure: str | None = None
    try:
        return await _write(context, model, material, operation)
    except GenerationCancelled:
        failure = CANCELLED
        return None
    except GenerationFailed as failed:
        stopped = RevisionStopped.because(failed.reason)
        failure = str(stopped)
        raise stopped from failed
    except asyncio.CancelledError:
        failure = "Cancelled"
        raise
    except Exception as exc:
        failure = type(exc).__name__
        raise
    finally:
        if failure is None:
            recorder.finish_operation(operation)
        else:
            recorder.fail_operation(operation, error=failure)


def _snapshot(context: JobContext, runtime: Runtime, request: RevisionRequest) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    # A read transaction: it needs no write lock, so it never makes a writer wait.
    with runtime.read_transaction() as session:
        return take_snapshot(
            session,
            runtime,
            user_id=job.user_id,
            article_id=job.article_id,
            request=request,
        )


async def _write(
    context: JobContext, model: PreparedModel, material: Material, operation: models.Operation
) -> Answer:
    deltas = Deltas(lambda text: context.emit("revision.delta", {"text": text}))
    answer = await write_revision(
        model,
        operation,
        material,
        on_text=deltas.add,
        cancelled=throttled(context.cancelled),
    )
    deltas.flush()
    return answer


__all__ = ["CANCELLED", "REVISE_ARTICLE", "RevisionStopped", "revise_article"]
