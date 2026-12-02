"""Model work is one article's: two articles of a project do not keep each other out, and each has
its own rate limit and its own jobs."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from account_helpers import Browser
from claim_helpers import Article
from document_helpers import doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.reviewing.limits import MAX_REVIEWS_PER_MINUTE
from groundscribe.reviewing.request import REVIEW_ARTICLE
from review_helpers import article_to_review, review_jobs
from review_helpers import ask as ask_for_a_review

BUSY = {"detail": "Something is still being written for this article. Wait for it or stop it."}
UNDER_WAY = {"detail": "A review of this article is already under way. Wait for it or stop it."}
TEXT = doc(heading(1, "A title"), paragraph(2, "Some words to read."))


def _draft(article: Article) -> int:
    return article.browser.post(
        f"{article.path}/draft", json={"pointers": "Why it failed"}
    ).status_code


def _check(article: Article) -> int:
    return article.browser.post(f"{article.path}/claims/check", json={"scope": "all"}).status_code


async def test_a_review_of_one_article_does_not_keep_a_draft_or_a_review_of_another_out(
    writer: Browser, check_runtime: Runtime
) -> None:
    first = article_to_review(writer, check_runtime, TEXT)
    second = Article(writer, check_runtime, TEXT, beside=first)
    assert ask_for_a_review(first).status_code == 202

    third = Article(writer, check_runtime, TEXT, beside=first)

    assert (_draft(first), _draft(second)) == (409, 202)
    again = ask_for_a_review(first)
    assert (again.status_code, again.json()) == (409, UNDER_WAY)
    # The draft of the second keeps its own review out, as it would for a project of one article.
    assert ask_for_a_review(second).status_code == 409
    other = ask_for_a_review(third)
    assert other.status_code == 202

    assert [job.dedupe_key for job in review_jobs(check_runtime, first.id)] == [
        f"review:{first.id}"
    ]
    assert [job.dedupe_key for job in review_jobs(check_runtime, third.id)] == [
        f"review:{third.id}"
    ]
    assert review_jobs(check_runtime, second.id) == []
    assert other.json()["job_id"] != writer.get(f"{first.path}/review").json()["running"]["job_id"]


async def test_the_jobs_of_two_articles_name_their_own_article_and_the_same_project(
    writer: Browser, check_runtime: Runtime
) -> None:
    first = article_to_review(writer, check_runtime, TEXT)
    second = Article(writer, check_runtime, TEXT, beside=first)

    assert (_check(first), _check(second), _draft(second)) == (202, 202, 202)

    with check_runtime.read_transaction() as session:
        jobs = list(session.scalars(select(Job).order_by(Job.created_at, Job.id)))
    assert {(job.kind, job.project_id, job.article_id) for job in jobs} == {
        ("check_claims", first.project_id, first.id),
        ("check_claims", first.project_id, second.id),
        ("draft_article", first.project_id, second.id),
    }
    assert {job.dedupe_key for job in jobs} == {
        f"check:{first.id}",
        f"check:{second.id}",
        f"draft:{second.id}",
    }


async def test_a_second_article_has_a_rate_limit_of_its_own(
    writer: Browser, check_runtime: Runtime
) -> None:
    first = article_to_review(writer, check_runtime, TEXT)
    second = Article(writer, check_runtime, TEXT, beside=first)
    with check_runtime.transaction() as session:
        # Requests that were made, whatever became of them, for the first article only.
        for _ in range(MAX_REVIEWS_PER_MINUTE):
            _enqueue_finished(session, first)

    assert ask_for_a_review(first).status_code == 429
    assert ask_for_a_review(second).status_code == 202


def _enqueue_finished(session: Session, article: Article) -> None:
    queue = JobQueue(session)
    job = queue.enqueue(kind=REVIEW_ARTICLE, article_id=article.id, project_id=article.project_id)
    queue.claim(worker_id="w")
    queue.complete(job.id, worker_id="w")
