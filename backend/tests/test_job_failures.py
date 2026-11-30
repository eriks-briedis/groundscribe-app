"""What the writer is told when a job of theirs failed, and how a stop is worded."""

from __future__ import annotations

import pytest

from groundscribe.api.job_failures import failure_for_the_writer
from groundscribe.checking.errors import CheckStopped
from groundscribe.drafting.errors import DraftStopped
from groundscribe.editing.errors import EditsStopped
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.stopped import JobStopped
from groundscribe.reviewing.errors import ReviewStopped
from groundscribe.revising.errors import RevisionStopped


def _job(kind: str, status: JobStatus, error_type: str | None, message: str | None) -> Job:
    return Job(kind=kind, status=status, error_type=error_type, error_message=message)


@pytest.mark.parametrize(
    ("stop", "name"),
    [
        (CheckStopped, "check"),
        (EditsStopped, "edits"),
        (DraftStopped, "draft"),
        (RevisionStopped, "revision"),
        (ReviewStopped, "review"),
    ],
)
def test_each_kind_of_stop_words_its_reason_and_its_unexpected_error_the_same_way(
    stop: type[JobStopped], name: str
) -> None:
    assert str(stop.because("the model is down")) == f"The {name} stopped: the model is down."
    assert str(stop.because("already a sentence.")) == f"The {name} stopped: already a sentence."
    assert str(stop.unexpected()) == (
        f"The {name} stopped because of an unexpected error. Try again."
    )


@pytest.mark.parametrize(
    ("kind", "stop"),
    [
        ("check_claims", CheckStopped),
        ("propose_edits", EditsStopped),
        ("draft_article", DraftStopped),
        ("revise_article", RevisionStopped),
        ("review_article", ReviewStopped),
    ],
)
def test_a_job_that_stopped_says_why_and_any_other_failure_says_to_try_again(
    kind: str, stop: type[JobStopped]
) -> None:
    said = str(stop.because("the key is gone"))

    assert failure_for_the_writer(_job(kind, JobStatus.FAILED, stop.__name__, said)) == said
    for error_type in ("RuntimeError", "WorkerLost", "KeyUnreadable"):
        job = _job(kind, JobStatus.FAILED, error_type, "private detail")
        assert failure_for_the_writer(job) == stop.unexpected_sentence()


def test_a_job_that_did_not_fail_has_no_error() -> None:
    assert failure_for_the_writer(_job("draft_article", JobStatus.SUCCEEDED, None, None)) is None
    assert failure_for_the_writer(_job("draft_article", JobStatus.CANCELLED, None, None)) is None


def test_a_job_of_a_kind_that_is_not_shown_to_writers_keeps_its_own_message() -> None:
    assert (
        failure_for_the_writer(_job("extract", JobStatus.FAILED, "Boom", "it broke")) == "it broke"
    )
