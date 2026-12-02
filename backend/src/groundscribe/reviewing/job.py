"""The ``review_article`` job: orchestration only.

It reads everything in one short transaction, then makes one model call with no transaction
open, and records the review in a second short one. The article is not written anywhere: the
result is the review, which the writer goes through note by note. What each step does is in the
module named after it.
"""

from __future__ import annotations

import asyncio

from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import KeyUnreadable, NoModelConnection
from groundscribe.connections.targets import PreparedModel
from groundscribe.jobs.stopped import CANCELLED
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationFailed
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.reviewing.apply import record
from groundscribe.reviewing.editor import ask_editor
from groundscribe.reviewing.errors import ReviewStopped
from groundscribe.reviewing.material import Material, prepare
from groundscribe.reviewing.repeats import Decided
from groundscribe.reviewing.request import REVIEW_ARTICLE, ReviewRequest
from groundscribe.reviewing.rounds import decided_against
from groundscribe.reviewing.schemas import EditorReview
from groundscribe.reviewing.snapshot import Snapshot, take_snapshot
from groundscribe.reviewing.verify import verify

_log = event_logger(__name__)


async def review_article(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Write the review of the article that the job's payload asks for.

    Raises :class:`~groundscribe.reviewing.errors.ReviewStopped`, with a sentence for the
    writer, when the review cannot be written: the model endpoint fails, the connection is gone
    or unusable, the article is too long or has no text, or something nobody foresaw broke. A
    job that was cancelled returns ``{"cancelled": True}``, which the worker discards because
    the job is no longer its to finish.
    """
    request = ReviewRequest.from_payload(context.job.payload)
    try:
        return await _run(context, runtime, request)
    except (ReviewStopped, asyncio.CancelledError):
        raise
    except Exception as exc:
        # The writer is told to try again; the log keeps what it was.
        job = context.job
        _log.error(
            "review.failed_unexpectedly",
            Correlation(
                user_id=job.user_id,
                project_id=job.project_id,
                article_id=job.article_id,
                job_id=job.id,
            ),
            error_type=type(exc).__name__,
            exception=exc,
        )
        raise ReviewStopped.unexpected() from exc


async def _run(context: JobContext, runtime: Runtime, request: ReviewRequest) -> JobOutcome:
    try:
        snapshot = await asyncio.to_thread(_snapshot, context, runtime, request.fresh)
    except (NoModelConnection, KeyUnreadable) as refusal:
        raise ReviewStopped.because(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    # In a thread: writing the article as Markdown is work for the processor.
    material = await asyncio.to_thread(prepare, snapshot, request.brief)
    try:
        # After the snapshot's transaction has ended: under a public-only policy this
        # resolves the endpoint's host name, which can take as long as the network does.
        model = await asyncio.to_thread(snapshot.connection.prepare, runtime)
    except EndpointValidationError as refusal:
        raise ReviewStopped.because(str(refusal)) from refusal

    answer = await _ask(context, runtime, snapshot, model, material)
    if answer is None:
        return JobOutcome(result={"cancelled": True})
    verified = verify(answer, snapshot.document, Decided(decided_against(snapshot.earlier)))
    with context.transaction() as session:
        result = record(
            session,
            snapshot,
            job_id=context.job.id,
            review=verified,
            brief=request.brief,
            fresh=request.fresh,
            now=runtime.clock(),
        )
    if result is None:
        return JobOutcome(result={"discarded": True})
    context.emit(
        "review.done",
        {
            "verdict": result["verdict"],
            "notes": result["notes"],
            "unplaced": result["unplaced"],
        },
    )
    return JobOutcome(result=result)


async def _ask(
    context: JobContext,
    runtime: Runtime,
    snapshot: Snapshot,
    model: PreparedModel,
    material: Material,
) -> EditorReview | None:
    """The model's review, or ``None`` when the writer stopped the run while it wrote.

    The provenance operation of the call ends as it ends, whatever ends the job.
    """
    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=REVIEW_ARTICLE,
        user_id=snapshot.user_id,
        project_id=snapshot.project_id,
        article_id=snapshot.article_id,
        job_id=context.job.id,
    )
    failure: str | None = None
    try:
        answer = await ask_editor(model, operation, material)
        if context.cancelled():
            failure = CANCELLED
            return None
        return answer
    except GenerationFailed as failed:
        stopped = ReviewStopped.because(failed.reason)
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


def _snapshot(context: JobContext, runtime: Runtime, fresh: bool) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    # A read transaction: it needs no write lock, so it never makes a writer wait.
    with runtime.read_transaction() as session:
        return take_snapshot(
            session, runtime, user_id=job.user_id, article_id=job.article_id, fresh=fresh
        )


__all__ = ["REVIEW_ARTICLE", "ReviewStopped", "review_article"]
