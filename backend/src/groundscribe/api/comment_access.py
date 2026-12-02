"""What the comment routes share: the answer every one of them gives, and how it is made."""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from groundscribe.api.comment_schemas import (
    CommentList,
    CommentOut,
    EditProposalOut,
    EditRun,
    EditTargetBlocks,
    EditTargetRange,
    LastEditRun,
)
from groundscribe.api.job_failures import failure_for_the_writer
from groundscribe.comments.enums import ProposalStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.models import Comment, EditProposal, EditProposalComment
from groundscribe.comments.proposals import ProposalLedger, ShownProposal
from groundscribe.editing.request import PROPOSE_EDITS, edit_key
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article

#: The ways a run ends that are shown, as the contract names them.
_ENDED: dict[JobStatus, Literal["succeeded", "failed", "cancelled"]] = {
    JobStatus.SUCCEEDED: "succeeded",
    JobStatus.FAILED: "failed",
    JobStatus.CANCELLED: "cancelled",
}


def comment_out(comment: Comment) -> CommentOut:
    return CommentOut(
        id=comment.id,
        body=comment.body,
        quote=comment.quote,
        scope=comment.scope,
        status=comment.status,
        error=comment.error,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


def proposal_out(shown: ShownProposal) -> EditProposalOut:
    proposal = shown.proposal
    target = _target_out(proposal.target)
    return EditProposalOut(
        id=proposal.id,
        job_id=proposal.job_id,
        comment_ids=list(shown.comment_ids),
        in_scope=proposal.in_scope,
        target=target,
        original=proposal.original,
        replacement=proposal.replacement,
        note=proposal.note,
        unverified_figures=list(proposal.unverified_figures),
        revision_ordinal=proposal.revision_ordinal,
        status=proposal.status,
        created_at=proposal.created_at,
        decided_at=proposal.decided_at,
    )


def _target_out(stored: dict[str, Any]) -> EditTargetRange | EditTargetBlocks:
    """The target as stored. One stored before targets said whether they are code or in place is
    neither."""
    if stored["kind"] == "range":
        return EditTargetRange.model_validate({"code": False, **stored})
    return EditTargetBlocks.model_validate({"in_place": False, **stored})


def comment_list(session: Session, article: Article) -> CommentList:
    """The comments in the article, the proposals to show, and the run's state."""
    return CommentList(
        comments=[comment_out(comment) for comment in CommentLedger(session).live(article)],
        proposals=[proposal_out(shown) for shown in ProposalLedger(session).shown(article)],
        run=run_state(session, article),
    )


def run_state(session: Session, article: Article) -> EditRun:
    """The run that is waiting or running, and how the last one that ended went."""
    queue = JobQueue(session)
    live = queue.active(edit_key(article.id))
    ended = queue.last_ended(PROPOSE_EDITS, article.id, _ENDED)
    return EditRun(
        running_job_id=None if live is None else live.id,
        last=None if ended is None else _last(session, ended),
    )


def _last(session: Session, job: Job) -> LastEditRun:
    """What the run did. A run that ended without a result, because it failed or was
    stopped, is described by the proposals it had stored by then."""
    counts = job.result or _stored(session, job)
    return LastEditRun(
        job_id=job.id,
        status=_ENDED[job.status],
        finished_at=job.completed_at or job.created_at,
        proposed=counts.get("proposed", 0),
        failed=counts.get("failed", 0),
        skipped=counts.get("skipped", 0),
        stale=counts.get("stale", 0),
        error=failure_for_the_writer(job),
    )


def _stored(session: Session, job: Job) -> dict[str, int]:
    """How many comments the run stored an edit for, and how many of those edits are out of date."""
    rows = session.execute(
        select(EditProposal.status, func.count(EditProposalComment.comment_id.distinct()))
        .join(EditProposalComment, EditProposal.id == EditProposalComment.proposal_id)
        .where(EditProposal.job_id == job.id, EditProposal.in_scope.is_(True))
        .group_by(EditProposal.status)
    )
    held = {"proposed": 0, "stale": 0}
    for status, comments in rows:
        held["stale" if status is ProposalStatus.STALE else "proposed"] += comments
    return held


__all__ = ["comment_list", "comment_out", "proposal_out", "run_state"]
