"""What the writer is told when a job of theirs failed: one sentence, by how it failed.

A job that stopped for a reason it knows says why in its own words. Whatever
else ended it (a worker that vanished, a fault in the job itself) is kept in the
job and the log, and the writer is told to try again. Every place that shows a
failed job to the writer goes through :func:`failure_for_the_writer`, so raw
exception text reaches none of them.
"""

from __future__ import annotations

from groundscribe.checking.errors import CheckStopped
from groundscribe.checking.request import CHECK_CLAIMS
from groundscribe.drafting.brief import DRAFT_ARTICLE
from groundscribe.drafting.errors import DraftStopped
from groundscribe.editing.errors import EditsStopped
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.stopped import JobStopped
from groundscribe.reviewing.errors import ReviewStopped
from groundscribe.reviewing.request import REVIEW_ARTICLE
from groundscribe.revising.errors import RevisionStopped
from groundscribe.revising.waiting import REVISE_ARTICLE

_STOPS: dict[str, type[JobStopped]] = {
    CHECK_CLAIMS: CheckStopped,
    PROPOSE_EDITS: EditsStopped,
    DRAFT_ARTICLE: DraftStopped,
    REVISE_ARTICLE: RevisionStopped,
    REVIEW_ARTICLE: ReviewStopped,
}


def failure_for_the_writer(job: Job) -> str | None:
    """Why the job failed, as a sentence; ``None`` if it did not fail.

    A job of a kind that is not shown to writers keeps its own message.
    """
    if job.status is not JobStatus.FAILED:
        return None
    stop = _STOPS.get(job.kind)
    if stop is None:
        return job.error_message
    return job.error_message if job.error_type == stop.__name__ else stop.unexpected_sentence()


__all__ = ["failure_for_the_writer"]
