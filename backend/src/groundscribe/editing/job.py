"""The ``propose_edits`` job: orchestration only.

It reads everything in one short read transaction, then alternates model calls
(with no transaction open) and short writing transactions, one per group of
comments, so a run that fails or is cancelled halfway keeps what it had already
recorded. What each step does is in the module named after it.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.connections.errors import KeyUnreadable, NoModelConnection
from groundscribe.connections.targets import PreparedModel
from groundscribe.editing.apply import Outcome, Recorder, Result
from groundscribe.editing.errors import MARK_MISSING, TOO_LONG, UNEXPECTED, EditsStopped
from groundscribe.editing.material import Article, ScopeTooLong, prepare
from groundscribe.editing.proposer import UNUSABLE_ANSWERS, propose
from groundscribe.editing.request import PROPOSE_EDITS, EditRequest
from groundscribe.editing.scopes import Group, Scope, locate
from groundscribe.editing.snapshot import CommentView, Snapshot, take_snapshot
from groundscribe.editing.verify import target_of, verify
from groundscribe.jobs.worker import JobContext, JobOutcome
from groundscribe.llm.endpoint import EndpointValidationError
from groundscribe.llm.generation import GenerationFailed
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.provenance import models

_log = event_logger(__name__)


@dataclass
class Tally:
    """What a run did, in comments, and how many suggestions it did not keep."""

    proposed: int = 0
    failed: int = 0
    skipped: int = 0
    stale: int = 0
    dropped: int = 0

    def count(self, outcome: Outcome, comments: int) -> None:
        """Add what ``outcome`` did to ``comments`` comments."""
        self.dropped += outcome.dropped
        match outcome.result:
            case Result.PROPOSED:
                self.proposed += comments
            case Result.STALE:
                self.stale += comments
            case Result.NO_CHANGE:
                self.failed += comments
            case Result.SKIPPED:
                self.skipped += comments

    def result(self) -> dict[str, Any]:
        return {
            "proposed": self.proposed,
            "failed": self.failed,
            "skipped": self.skipped,
            "stale": self.stale,
        }


async def propose_edits(context: JobContext, *, runtime: Runtime) -> JobOutcome:
    """Propose edits for the comments the job's payload names.

    Raises :class:`~groundscribe.editing.errors.EditsStopped`, with a sentence
    for the writer, when the run cannot go on: the model endpoint fails (after the
    groups already answered were recorded), the connection is gone or unusable, or
    something nobody foresaw broke.
    """
    request = EditRequest.from_payload(context.job.payload)
    try:
        snapshot = await asyncio.to_thread(_snapshot, runtime, context, request)
    except (NoModelConnection, KeyUnreadable) as refusal:
        raise EditsStopped.because(str(refusal)) from refusal
    if snapshot is None:
        return JobOutcome(result={"discarded": True})

    plan = locate(snapshot.article.document, snapshot.comments)
    tally = Tally(skipped=len(plan.missing))
    if plan.missing:
        with context.transaction() as session:
            Recorder(
                session, snapshot, job_id=context.job.id, blobs=runtime.blobs, now=runtime.clock()
            ).fail(plan.missing, MARK_MISSING)
    if not plan.groups:
        return _finished(context, tally)
    try:
        # After the snapshot's transaction has ended: under a public-only policy this
        # resolves the endpoint's host name, which can take as long as the network does.
        model = await asyncio.to_thread(snapshot.article.connection.prepare, runtime)
    except EndpointValidationError as refusal:
        raise EditsStopped.because(str(refusal)) from refusal

    recorder = runtime.recorder()
    operation = recorder.start_operation(
        kind=PROPOSE_EDITS, user_id=snapshot.user_id, project_id=snapshot.project_id
    )
    # What the operation ends as, whatever ends the job, a cancellation included.
    failure: str | None = None
    try:
        article = await asyncio.to_thread(
            Article.read,
            snapshot.article.document,
            snapshot.article.claims,
            snapshot.article.segments,
        )
        scopes = [group.scope for group in plan.groups]
        await _Run(context, runtime, snapshot, article, scopes, model, operation, tally).answer(
            plan.groups
        )
    except GenerationFailed as stopped:
        sentence = EditsStopped.because(stopped.reason)
        failure = str(sentence)
        raise sentence from stopped
    except asyncio.CancelledError:
        failure = "Cancelled"
        raise
    except Exception as exc:
        # The writer is told to try again; the log keeps what it was.
        failure = type(exc).__name__
        _log.error(
            "edits.failed_unexpectedly",
            Correlation(
                user_id=snapshot.user_id, project_id=snapshot.project_id, job_id=context.job.id
            ),
            error_type=failure,
            exception=exc,
        )
        raise EditsStopped(UNEXPECTED) from exc
    finally:
        if failure is None:
            recorder.finish_operation(operation)
        else:
            recorder.fail_operation(operation, error=failure)
    return _finished(context, tally)


def _finished(context: JobContext, tally: Tally) -> JobOutcome:
    result = tally.result()
    if tally.dropped:
        _log.info(
            "edits.suggestions_dropped",
            Correlation(job_id=context.job.id),
            dropped=tally.dropped,
        )
    context.emit("edits.done", result)
    return JobOutcome(result=result)


def _snapshot(runtime: Runtime, context: JobContext, request: EditRequest) -> Snapshot | None:
    job = context.job
    if job.user_id is None:
        return None
    # A read transaction: everything a run reads is read at once, and nothing in
    # it needs the database's write lock.
    with runtime.read_transaction() as session:
        return take_snapshot(
            session, runtime, user_id=job.user_id, project_id=job.project_id, request=request
        )


@dataclass
class _Run:
    """What answering the groups of one run shares."""

    context: JobContext
    runtime: Runtime
    snapshot: Snapshot
    article: Article
    scopes: list[Scope]
    model: PreparedModel
    operation: models.Operation
    tally: Tally

    async def answer(self, groups: Sequence[Group]) -> None:
        """Answer the groups one by one, recording each before asking about the next."""
        for done, group in enumerate(groups, start=1):
            if self.context.cancelled():
                break
            await self._group(group)
            self.context.emit("edits.progress", {"done": done, "total": len(groups)})

    async def _group(self, group: Group) -> None:
        """Ask the model about one group, verify the answer and record the outcome."""
        try:
            material = prepare(self.article, group)
        except ScopeTooLong:
            self.tally.failed += self.tell(group.comments, TOO_LONG)
            return
        try:
            answer = await propose(self.model, self.operation, material)
        except GenerationFailed as stopped:
            if stopped.error_type not in UNUSABLE_ANSWERS:
                raise
            self.tally.failed += self.tell(group.comments, UNUSABLE_ANSWERS[stopped.error_type])
            return
        verified = verify(answer, material, self.article, self.scopes)
        target = target_of(self.article, group.scope, material.quote)
        with self.context.transaction() as session:
            outcome = self._recorder(session).record(group, material, verified, target)
        self.tally.count(outcome, len(group.comments))
        self.tally.dropped += verified.dropped
        if outcome.proposal_ids:
            self.context.emit(
                "edits.proposed",
                {
                    "proposal_ids": list(outcome.proposal_ids),
                    "comment_ids": list(outcome.comment_ids),
                },
            )

    def tell(self, comments: Sequence[CommentView], sentence: str) -> int:
        """Tell the comments why there is no edit for them; how many comments there are."""
        if comments:
            with self.context.transaction() as session:
                self._recorder(session).fail(comments, sentence)
        return len(comments)

    def _recorder(self, session: Session) -> Recorder:
        return Recorder(
            session,
            self.snapshot,
            job_id=self.context.job.id,
            blobs=self.runtime.blobs,
            now=self.runtime.clock(),
        )


__all__ = ["PROPOSE_EDITS", "EditsStopped", "propose_edits"]
