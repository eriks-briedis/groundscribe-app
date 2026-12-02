"""The ``draft_article`` job: orchestration only.

It reads everything in one short transaction, then makes one model call with no
transaction open, recording its text as events while it arrives. The article is
not written anywhere: the result is the Markdown, and the web app puts it into
the editor. What each step does is in the module named after it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import KeyUnreadable, NoModelConnection
from groundscribe.connections.targets import PreparedModel
from groundscribe.document.text import count_words
from groundscribe.drafting.brief import DRAFT_ARTICLE, Brief
from groundscribe.drafting.errors import DraftStopped
from groundscribe.drafting.material import Material, choose_material
from groundscribe.drafting.snapshot import Snapshot, take_snapshot
from groundscribe.drafting.writer import write_draft
from groundscribe.jobs.pacing import Deltas, throttled
from groundscribe.jobs.stopped import CANCELLED
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationCancelled, GenerationFailed
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.provenance import models

_log = event_logger(__name__)


async def draft_article(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Write the draft the job's payload asks for.

    Raises :class:`~groundscribe.drafting.errors.DraftStopped`, with a sentence for
    the writer, when the draft cannot be written: the model endpoint fails, the
    connection is gone or unusable, or something nobody foresaw broke. A job that
    was cancelled stops reading the model's answer at its next piece, says nothing
    more, and returns ``{"cancelled": True}``, which the worker discards because
    the job is no longer its to finish.
    """
    brief = Brief.from_payload(context.job.payload)
    try:
        return await _run(context, runtime, brief)
    except (DraftStopped, asyncio.CancelledError):
        raise
    except Exception as exc:
        # The writer is told to try again; the log keeps what it was.
        job = context.job
        _log.error(
            "draft.failed_unexpectedly",
            Correlation(
                user_id=job.user_id,
                project_id=job.project_id,
                article_id=job.article_id,
                job_id=job.id,
            ),
            error_type=type(exc).__name__,
            exception=exc,
        )
        raise DraftStopped.unexpected() from exc


async def _run(context: JobContext, runtime: Runtime, brief: Brief) -> JobOutcome:
    try:
        snapshot = await asyncio.to_thread(_snapshot, context, runtime, brief)
    except (NoModelConnection, KeyUnreadable) as refusal:
        raise DraftStopped.because(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    try:
        # After the snapshot's transaction has ended: under a public-only policy this
        # resolves the endpoint's host name, which can take as long as the network does.
        model = await asyncio.to_thread(snapshot.connection.prepare, runtime)
    except EndpointValidationError as refusal:
        raise DraftStopped.because(str(refusal)) from refusal
    # In a thread: ranking every passage of every source is work for the processor.
    material = await asyncio.to_thread(choose_material, snapshot.passages, snapshot.samples, brief)
    if brief.is_blank and not material.sources:
        raise DraftStopped.because(
            "no pointers were given, and the chosen sources have no text to draft from"
        )

    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=DRAFT_ARTICLE,
        user_id=snapshot.user_id,
        project_id=snapshot.project_id,
        article_id=snapshot.article_id,
        job_id=context.job.id,
    )
    try:
        result = await _write(context, model, brief, material, operation)
    except GenerationCancelled:
        recorder.fail_operation(operation, error=CANCELLED)
        return JobOutcome(result={"cancelled": True})
    except GenerationFailed as failure:
        stopped = DraftStopped.because(failure.reason)
        recorder.fail_operation(operation, error=str(stopped))
        raise stopped from failure
    except Exception as exc:
        recorder.fail_operation(operation, error=type(exc).__name__)
        raise
    recorder.finish_operation(operation)
    return JobOutcome(result=result)


def _snapshot(context: JobContext, runtime: Runtime, brief: Brief) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    # A read transaction: it needs no write lock, so it never makes a writer wait.
    with runtime.read_transaction() as session:
        return take_snapshot(
            session, runtime, user_id=job.user_id, article_id=job.article_id, brief=brief
        )


async def _write(
    context: JobContext,
    model: PreparedModel,
    brief: Brief,
    material: Material,
    operation: models.Operation,
) -> dict[str, Any]:
    deltas = Deltas(lambda text: context.emit("draft.delta", {"text": text}))
    markdown = await write_draft(
        model,
        operation,
        brief,
        material,
        on_text=deltas.add,
        cancelled=throttled(context.cancelled),
    )
    deltas.flush()
    done = {
        "markdown": markdown,
        "words": count_words(markdown),
        "sources_used": material.sources_used,
        "sources_cut": material.cut,
    }
    context.emit("draft.done", done)
    return done


__all__ = ["CANCELLED", "DRAFT_ARTICLE", "DraftStopped", "draft_article"]
