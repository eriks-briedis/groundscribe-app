"""What the claim routes share: loading claims for their owner, and their shapes.

Every route under ``/projects/{project_id}/claims`` starts with
:func:`~groundscribe.api.project_access.owned_project`, and a claim is found
only in its own project, so a claim of somebody else's, or of another of the
writer's articles, is not found whatever is asked of it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from functools import partial

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.api.claim_schemas import (
    ClaimCheckState,
    ClaimCounts,
    ClaimDetail,
    ClaimEventOut,
    ClaimOut,
    EvidenceOut,
    LastCheck,
    PendingAnchor,
    Resolution,
)
from groundscribe.api.source_access import segment_out
from groundscribe.api.source_schemas import SourceRef
from groundscribe.app.runtime import Runtime
from groundscribe.checking.errors import UNEXPECTED, CheckStopped
from groundscribe.checking.request import CHECK_CLAIMS, check_key
from groundscribe.claims.enums import ClaimState, EventActor
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger, EvidenceView
from groundscribe.claims.models import Claim
from groundscribe.claims.sync import reconcile
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project
from groundscribe.projects.saving import Reconcile


def claim_reconciler(session: Session) -> Reconcile:
    """What a save or restore owes the project's claims (see :mod:`groundscribe.claims.sync`)."""
    return partial(reconcile, session)


def author_stamp(session: Session, runtime: Runtime, project: Project) -> Stamp:
    """Now, at the project's current revision, by the writer."""
    return Stamp(runtime.clock(), ClaimLedger(session).head_ordinal(project), EventActor.AUTHOR)


def counts_out(claims: Sequence[Claim]) -> ClaimCounts:
    """The attached claims in each state; every state is present."""
    held = dict.fromkeys(ClaimState, 0)
    for claim in claims:
        if claim.attached:
            held[claim.state] += 1
    return ClaimCounts(**{state.value: count for state, count in held.items()})


def evidence_out(view: EvidenceView) -> EvidenceOut:
    evidence = view.evidence
    return EvidenceOut(
        id=evidence.id,
        source=SourceRef(id=evidence.source_id, name=view.source_name),
        source_revision_ordinal=evidence.source_revision_ordinal,
        segment_ordinal=evidence.segment_ordinal,
        locator=None if view.segment is None else segment_out(view.segment).locator,
        locator_kind=view.locator_kind,
        segment_text=None if view.segment is None else view.segment.text,
        quote=evidence.quote,
        note=evidence.note,
        stance=evidence.stance,
        attached_by=evidence.attached_by,
        stale=evidence.stale,
        created_at=evidence.created_at,
    )


def claim_out(claim: Claim, evidence: Sequence[EvidenceView]) -> ClaimOut:
    resolved_at: datetime | None = claim.resolved_at
    return ClaimOut(
        id=claim.id,
        text=claim.text,
        state=claim.state,
        kind=claim.kind,
        origin=claim.origin,
        reason=claim.reason,
        attached=claim.attached,
        pending_anchor=None
        if claim.pending_anchor is None
        else PendingAnchor.model_validate(claim.pending_anchor),
        checked_at=claim.checked_at,
        checked_revision_ordinal=claim.checked_revision_ordinal,
        checked_by=claim.checked_by,
        resolution=(
            None
            if claim.resolved_reason is None or resolved_at is None
            else Resolution(
                reason=claim.resolved_reason, note=claim.resolved_note, resolved_at=resolved_at
            )
        ),
        evidence=[evidence_out(view) for view in evidence],
        updated_at=claim.updated_at,
    )


def claims_out(session: Session, project: Project, claims: Sequence[Claim]) -> list[ClaimOut]:
    """The claims with their evidence, which is read for all of them in one query."""
    evidence = ClaimLedger(session).evidence(Claim.project_id == project.id)
    return [claim_out(claim, evidence.get(claim.id, [])) for claim in claims]


def check_status_out(session: Session, project: Project) -> ClaimCheckState:
    """The check that is waiting or running, and how the last one that ended went."""
    live = JobQueue(session).active(check_key(project.id))
    ended = session.scalars(
        select(Job)
        .where(
            Job.kind == CHECK_CLAIMS,
            Job.project_id == project.id,
            Job.status.in_((JobStatus.SUCCEEDED, JobStatus.FAILED)),
        )
        .order_by(Job.completed_at.desc(), Job.id)
        .limit(1)
    ).first()
    return ClaimCheckState(
        running_job_id=None if live is None else live.id,
        last=None
        if ended is None
        else LastCheck(
            finished_at=ended.completed_at or ended.created_at,
            revision_ordinal=ended.result.get("revision_ordinal"),
            checked=ended.result.get("checked", 0),
            proposed=ended.result.get("proposed", 0),
            discarded=ended.result.get("discarded", 0),
            error=_error_for_the_writer(ended),
        ),
    )


def _error_for_the_writer(job: Job) -> str | None:
    """Why a failed check stopped, in a sentence a writer can use; ``None`` if it did not fail.

    A check says why it stopped in its own words. Whatever else ended the job
    (a worker that vanished, a fault in the job itself) is kept in the job and
    the log, and the writer is told to try again.
    """
    if job.status is not JobStatus.FAILED:
        return None
    return job.error_message if job.error_type == CheckStopped.__name__ else UNEXPECTED


def single_claim_out(session: Session, claim: Claim) -> ClaimOut:
    evidence = ClaimLedger(session).evidence(Claim.id == claim.id)
    return claim_out(claim, evidence.get(claim.id, []))


def claim_detail(session: Session, claim: Claim) -> ClaimDetail:
    events = History(session, claim.project_id).of(claim)
    return ClaimDetail(
        **single_claim_out(session, claim).model_dump(),
        events=[
            ClaimEventOut(
                sequence=event.sequence,
                kind=event.kind,
                revision_ordinal=event.revision_ordinal,
                actor=event.actor,
                summary=event.summary,
                created_at=event.created_at,
            )
            for event in events
        ],
    )


__all__ = [
    "author_stamp",
    "check_status_out",
    "claim_detail",
    "claim_out",
    "claim_reconciler",
    "claims_out",
    "counts_out",
    "evidence_out",
    "single_claim_out",
]
