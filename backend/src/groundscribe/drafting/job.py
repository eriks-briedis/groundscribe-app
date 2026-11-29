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
from groundscribe.connections.errors import NoModelConnection
from groundscribe.document.text import count_words
from groundscribe.drafting.brief import DRAFT_ARTICLE, Brief
from groundscribe.drafting.material import Material, choose_material
from groundscribe.drafting.pacing import Deltas, throttled
from groundscribe.drafting.snapshot import Snapshot, take_snapshot
from groundscribe.drafting.writer import write_draft
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationCancelled, GenerationFailed
from groundscribe.provenance import models

CANCELLED = "Cancelled by the writer."


class DraftStopped(Exception):
    """The draft could not be written; the message is a sentence for the writer."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"The draft stopped: {reason if reason.endswith('.') else f'{reason}.'}")


async def draft_article(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Write the draft the job's payload asks for.

    Raises :class:`DraftStopped` when the model endpoint fails. A job that was
    cancelled stops reading the model's answer at its next piece, says nothing
    more, and returns ``{"cancelled": True}``, which the worker discards because
    the job is no longer its to finish.
    """
    brief = Brief.from_payload(context.job.payload)
    try:
        snapshot = await asyncio.to_thread(_snapshot, context, runtime, brief)
    except (NoModelConnection, EndpointValidationError) as refusal:
        raise DraftStopped(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    # In a thread: ranking every passage of every source is work for the processor.
    material = await asyncio.to_thread(choose_material, snapshot.passages, snapshot.samples, brief)
    if brief.is_blank and not material.sources:
        raise DraftStopped(
            "no pointers were given, and the chosen sources have no text to draft from"
        )

    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=DRAFT_ARTICLE, user_id=snapshot.user_id, project_id=snapshot.project_id
    )
    try:
        result = await _write(context, snapshot, brief, material, operation)
    except GenerationCancelled:
        recorder.fail_operation(operation, error=CANCELLED)
        return JobOutcome(result={"cancelled": True})
    except GenerationFailed as failure:
        stopped = DraftStopped(failure.reason)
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
            session, runtime, user_id=job.user_id, project_id=job.project_id, brief=brief
        )


async def _write(
    context: JobContext,
    snapshot: Snapshot,
    brief: Brief,
    material: Material,
    operation: models.Operation,
) -> dict[str, Any]:
    deltas = Deltas(lambda text: context.emit("draft.delta", {"text": text}))
    markdown = await write_draft(
        snapshot.model,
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
