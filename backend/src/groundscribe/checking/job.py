"""The ``check_claims`` job: orchestration only.

It reads everything in one short transaction, then alternates model calls
(with no transaction open) and short writing transactions, one per batch, so a
check that fails or is cancelled halfway keeps what it had already recorded.
What each step does is in the module named after it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from groundscribe.app.runtime import Runtime
from groundscribe.checking.apply import Tally, apply_judgements
from groundscribe.checking.detection import (
    Proposal,
    blocks_to_scan,
    covered_ranges,
    detect_claims,
)
from groundscribe.checking.request import CHECK_CLAIMS, CheckRequest
from groundscribe.checking.retrieval import retrieve
from groundscribe.checking.snapshot import Snapshot, take_snapshot
from groundscribe.checking.verdicts import Judgement, batches, judge, no_passage
from groundscribe.connections.errors import NoModelConnection
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationFailed
from groundscribe.provenance import models

NO_SOURCES = "no_sources"


class CheckStopped(Exception):
    """The check could not go on; the message is a sentence for the writer."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"The check stopped: {reason if reason.endswith('.') else f'{reason}.'}")


async def check_claims(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Check the article the job names, as its payload says.

    Raises :class:`CheckStopped` when the model endpoint fails, after
    recording what had been judged before it did.
    """
    request = CheckRequest.from_payload(context.job.payload)
    try:
        snapshot = await asyncio.to_thread(_snapshot, context, runtime)
    except (NoModelConnection, EndpointValidationError) as refusal:
        raise CheckStopped(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    if not snapshot.segments:
        result: dict[str, Any] = {"checked": 0, "proposed": 0, "discarded": 0, "note": NO_SOURCES}
        context.emit("claims.checked", result)
        return JobOutcome(result=result)

    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=CHECK_CLAIMS, user_id=snapshot.user_id, project_id=snapshot.project_id
    )
    try:
        result = await _check(context, runtime, snapshot, request, operation)
    except GenerationFailed as failure:
        stopped = CheckStopped(failure.reason)
        recorder.fail_operation(operation, error=str(stopped))
        raise stopped from failure
    except Exception as exc:
        recorder.fail_operation(operation, error=type(exc).__name__)
        raise
    recorder.finish_operation(operation)
    context.emit("claims.checked", result)
    return JobOutcome(result=result)


def _snapshot(context: JobContext, runtime: Runtime) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    with context.transaction() as session:
        return take_snapshot(session, runtime, user_id=job.user_id, project_id=job.project_id)


async def _check(
    context: JobContext,
    runtime: Runtime,
    snapshot: Snapshot,
    request: CheckRequest,
    operation: models.Operation,
) -> dict[str, Any]:
    tally = Tally()
    rejected = 0
    capped = False
    proposals: tuple[Proposal, ...] = ()
    if request.finds_new_claims:
        covered = covered_ranges(
            snapshot.document, {claim.id for claim in snapshot.claims}, snapshot.pending
        )
        detection = await detect_claims(
            snapshot.model,
            operation,
            blocks_to_scan(snapshot.document, covered),
            covered,
            cancelled=context.cancelled,
        )
        proposals, rejected, capped = detection.proposals, detection.rejected, detection.capped

    claims = [claim for claim in snapshot.claims if request.judges(claim.id, claim.state)]
    # In a thread: ranking every passage of every source is work for the processor.
    subjects = await asyncio.to_thread(retrieve, claims, proposals, snapshot.segments)
    total = len(subjects)
    done = 0
    unjudged = 0

    unmatched = [no_passage(subject) for subject in subjects if not subject.candidates]
    if unmatched:
        tally.add(_apply(context, runtime, snapshot, unmatched))
        done += len(unmatched)
        context.emit("claims.progress", {"done": done, "total": total})
    for group in batches([subject for subject in subjects if subject.candidates]):
        if context.cancelled():
            break
        judged = await judge(snapshot.model, operation, group)
        tally.add(_apply(context, runtime, snapshot, judged.judgements))
        unjudged += judged.unjudged
        done += len(group)
        context.emit("claims.progress", {"done": done, "total": total})

    return {
        "checked": tally.checked,
        "proposed": tally.proposed,
        "discarded": tally.discarded,
        "unjudged": unjudged,
        "rejected_detections": rejected + tally.dropped,
        "capped": capped,
        "revision_ordinal": snapshot.revision_ordinal,
        "note": None,
    }


def _apply(
    context: JobContext, runtime: Runtime, snapshot: Snapshot, judgements: list[Judgement]
) -> Tally:
    with context.transaction() as session:
        return apply_judgements(
            session, snapshot, judgements, blobs=runtime.blobs, now=runtime.clock()
        )


__all__ = ["CHECK_CLAIMS", "NO_SOURCES", "CheckStopped", "check_claims"]
