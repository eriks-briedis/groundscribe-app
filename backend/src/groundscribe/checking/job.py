"""The ``check_claims`` job: orchestration only.

It reads everything in one short read transaction, then alternates model calls
(with no transaction open) and short writing transactions, one per batch, so a
check that fails or is cancelled halfway keeps what it had already recorded.
What each step does is in the module named after it.
"""

from __future__ import annotations

import asyncio
from typing import Any

from groundscribe.app.runtime import Runtime
from groundscribe.checking.apply import Tally, apply_judgements, apply_unjudged
from groundscribe.checking.detection import (
    Proposal,
    blocks_to_scan,
    covered_ranges,
    detect_claims,
)
from groundscribe.checking.errors import CheckStopped
from groundscribe.checking.request import CHECK_CLAIMS, CheckRequest
from groundscribe.checking.retrieval import retrieve
from groundscribe.checking.snapshot import Snapshot, take_snapshot
from groundscribe.checking.verdicts import Judgement, batches, judge, no_passage
from groundscribe.connections.errors import KeyUnreadable, NoModelConnection
from groundscribe.connections.targets import PreparedModel
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationFailed
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.provenance import models

NO_SOURCES = "no_sources"

_log = event_logger(__name__)


async def check_claims(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Check the article the job names, as its payload says.

    Raises :class:`~groundscribe.checking.errors.CheckStopped`, with a sentence for
    the writer, when the check cannot go on: the model endpoint fails (after the
    results already judged were recorded), the connection is gone or unusable, or
    something nobody foresaw broke.
    """
    request = CheckRequest.from_payload(context.job.payload)
    try:
        snapshot = await asyncio.to_thread(_snapshot, runtime, context)
    except (NoModelConnection, KeyUnreadable) as refusal:
        raise CheckStopped.because(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})
    if not snapshot.segments and not request.finds_new_claims:
        # Nothing to judge against, and nothing asked to be found: no model is called.
        result: dict[str, Any] = {"checked": 0, "proposed": 0, "discarded": 0, "note": NO_SOURCES}
        context.emit("claims.checked", result)
        return JobOutcome(result=result)
    try:
        # After the snapshot's transaction has ended: under a public-only policy this
        # resolves the endpoint's host name, which can take as long as the network does.
        model = await asyncio.to_thread(snapshot.connection.prepare, runtime)
    except EndpointValidationError as refusal:
        raise CheckStopped.because(str(refusal)) from refusal

    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=CHECK_CLAIMS,
        user_id=snapshot.user_id,
        project_id=snapshot.project_id,
        article_id=snapshot.article_id,
        job_id=context.job.id,
    )
    # What the operation ends as, whatever ends the job, a cancellation included.
    failure: str | None = None
    try:
        result = await _check(context, runtime, snapshot, model, request, operation)
    except GenerationFailed as stopped:
        sentence = CheckStopped.because(stopped.reason)
        failure = str(sentence)
        raise sentence from stopped
    except asyncio.CancelledError:
        failure = "Cancelled"
        raise
    except Exception as exc:
        # The writer is told to try again; the log keeps what it was.
        failure = type(exc).__name__
        _log.error(
            "check.failed_unexpectedly",
            Correlation(
                user_id=snapshot.user_id,
                project_id=snapshot.project_id,
                article_id=snapshot.article_id,
                job_id=context.job.id,
            ),
            error_type=failure,
            exception=exc,
        )
        raise CheckStopped.unexpected() from exc
    finally:
        if failure is None:
            recorder.finish_operation(operation)
        else:
            recorder.fail_operation(operation, error=failure)
    context.emit("claims.checked", result)
    return JobOutcome(result=result)


def _snapshot(runtime: Runtime, context: JobContext) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    # A read transaction: everything a check reads is read at once, and nothing in
    # it needs the database's write lock.
    with runtime.read_transaction() as session:
        return take_snapshot(session, runtime, user_id=job.user_id, article_id=job.article_id)


async def _check(
    context: JobContext,
    runtime: Runtime,
    snapshot: Snapshot,
    model: PreparedModel,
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
            model,
            operation,
            blocks_to_scan(snapshot.document, covered),
            covered,
            declined=snapshot.declined,
            cancelled=context.cancelled,
        )
        proposals, rejected, capped = detection.proposals, detection.rejected, detection.capped

    unjudged = 0
    note = None
    if not snapshot.segments:
        # An article can be drafted before it has sources. What was found is kept as
        # claims nobody has judged yet, and a source added later lets an open check judge them.
        note = NO_SOURCES
        tally.add(_apply_unjudged(context, runtime, snapshot, proposals))
    else:
        claims = [
            claim for claim in snapshot.claims if request.judges(claim, snapshot.sources_ready_at)
        ]
        # In a thread: ranking every passage of every source is work for the processor.
        subjects = await asyncio.to_thread(retrieve, claims, proposals, snapshot.segments)
        total = len(subjects)
        done = 0

        unmatched = [no_passage(subject) for subject in subjects if not subject.candidates]
        if unmatched:
            tally.add(_apply(context, runtime, snapshot, unmatched))
            done += len(unmatched)
            context.emit("claims.progress", {"done": done, "total": total})
        for group in batches([subject for subject in subjects if subject.candidates]):
            if context.cancelled():
                break
            judged = await judge(model, operation, group)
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
        "note": note,
    }


def _apply(
    context: JobContext, runtime: Runtime, snapshot: Snapshot, judgements: list[Judgement]
) -> Tally:
    with context.transaction() as session:
        return apply_judgements(
            session, snapshot, judgements, blobs=runtime.blobs, now=runtime.clock()
        )


def _apply_unjudged(
    context: JobContext, runtime: Runtime, snapshot: Snapshot, proposals: tuple[Proposal, ...]
) -> Tally:
    with context.transaction() as session:
        return apply_unjudged(
            session, snapshot, proposals, blobs=runtime.blobs, now=runtime.clock()
        )


__all__ = ["CHECK_CLAIMS", "NO_SOURCES", "CheckStopped", "check_claims"]
