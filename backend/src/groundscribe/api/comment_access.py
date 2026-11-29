"""What the comment routes share: the answer every one of them gives, and how it is made."""

from __future__ import annotations

from typing import Literal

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
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.models import Comment, EditProposal, EditProposalComment
from groundscribe.comments.proposals import ProposalLedger, ShownProposal
from groundscribe.editing.errors import UNEXPECTED, EditsStopped
from groundscribe.editing.request import PROPOSE_EDITS, edit_key
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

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
        status=comment.status,
        error=comment.error,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


def proposal_out(shown: ShownProposal) -> EditProposalOut:
    proposal = shown.proposal
    target = (
        EditTargetRange.model_validate(proposal.target)
        if proposal.target["kind"] == "range"
        else EditTargetBlocks.model_validate(proposal.target)
    )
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


def comment_list(session: Session, project: Project) -> CommentList:
    """The comments in the article, the proposals to show, and the run's state."""
    return CommentList(
        comments=[comment_out(comment) for comment in CommentLedger(session).live(project)],
        proposals=[proposal_out(shown) for shown in ProposalLedger(session).shown(project)],
        run=run_state(session, project),
    )


def run_state(session: Session, project: Project) -> EditRun:
    """The run that is waiting or running, and how the last one that ended went."""
    live = JobQueue(session).active(edit_key(project.id))
    ended = session.scalars(
        select(Job)
        .where(
            Job.kind == PROPOSE_EDITS,
            Job.project_id == project.id,
            Job.status.in_(list(_ENDED)),
        )
        .order_by(Job.completed_at.desc(), Job.id)
        .limit(1)
    ).first()
    return EditRun(
        running_job_id=None if live is None else live.id,
        last=None if ended is None else _last(session, ended),
    )


def _last(session: Session, job: Job) -> LastEditRun:
    """What the run did. A run that ended without a result, because it failed or was
    stopped, is described by the proposals it had stored by then."""
    counts = job.result or {"proposed": _stored(session, job), "failed": 0, "skipped": 0}
    return LastEditRun(
        job_id=job.id,
        status=_ENDED[job.status],
        finished_at=job.completed_at or job.created_at,
        proposed=counts.get("proposed", 0),
        failed=counts.get("failed", 0),
        skipped=counts.get("skipped", 0),
        error=_error_for_the_writer(job),
    )


def _stored(session: Session, job: Job) -> int:
    """How many comments the run stored an edit for."""
    held = session.scalar(
        select(func.count(EditProposalComment.comment_id.distinct()))
        .join(EditProposal, EditProposal.id == EditProposalComment.proposal_id)
        .where(EditProposal.job_id == job.id, EditProposal.in_scope.is_(True))
    )
    return held or 0


def _error_for_the_writer(job: Job) -> str | None:
    """Why a failed run stopped, in a sentence a writer can use; ``None`` if it did not fail.

    A run says why it stopped in its own words. Whatever else ended the job (a
    worker that vanished, a fault in the job itself) is kept in the job and the
    log, and the writer is told to try again.
    """
    if job.status is not JobStatus.FAILED:
        return None
    return job.error_message if job.error_type == EditsStopped.__name__ else UNEXPECTED


__all__ = ["comment_list", "comment_out", "proposal_out", "run_state"]
