"""What the review tests share: an article, the routes as called, a scripted model and a worker."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from checking_helpers import events_of
from claim_helpers import Article
from connection_helpers import saved
from groundscribe.app.runtime import Runtime
from groundscribe.document import Document
from groundscribe.jobs.models import Job
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.reviewing.job import review_article
from groundscribe.reviewing.request import REVIEW_ARTICLE
from revision_helpers import CLOSING, INTRO, SECOND, TITLE, article_document

#: What the model is scripted under: the call key of the template.
REVIEW = "review_article"

SUMMARY = "The article makes its point, but it hides the cause of the failures."


def note(
    kind: str = "clarity",
    body: str = "Say what multi-hop means.",
    quote: str | None = SECOND,
    weight: str = "must",
    **extra: Any,
) -> dict[str, Any]:
    """One note as the model returns it: about ``quote``, or about the whole article without one."""
    return {
        "kind": kind,
        "weight": weight,
        "body": body,
        "scope": "article" if quote is None else "selection",
        "quote": quote or "",
    } | extra


def review(
    *notes: dict[str, Any], verdict: str | None = None, summary: str = SUMMARY
) -> dict[str, Any]:
    """What the model returns for a review. Unless told, the verdict is the one the notes ask
    for: ``nearly_ready`` when one of them holds publication back, ``ready`` when none does."""
    blocking = any(each["weight"] == "must" for each in notes)
    verdict = verdict or ("nearly_ready" if blocking else "ready")
    return {"verdict": verdict, "summary": summary, "notes": list(notes)}


def say(client: FakeLLMClient, *notes: dict[str, Any], **fields: str) -> None:
    """Script the model to return a review with ``notes``."""
    client.script_response(REVIEW, review(*notes, **fields))


def article_to_review(
    browser: Browser, runtime: Runtime, document: Document | None = None
) -> Article:
    """An article with a saved model connection: ``article_document`` by default."""
    saved(browser)
    return Article(browser, runtime, document or article_document())


def url(article: Article, *tail: str) -> str:
    return "/".join([f"/projects/{article.id}/review", *tail])


def ask(article: Article, **body: Any) -> ClientResponse:
    return article.browser.post(url(article), json=body)


def state(article: Article) -> dict[str, Any]:
    response = article.browser.get(url(article))
    assert response.status_code == 200, response.text
    return dict(response.json())


def stop(article: Article) -> ClientResponse:
    return article.browser.delete(url(article))


def decide(
    article: Article, note_id: str, decision: str, comment_id: str | None = None
) -> ClientResponse:
    body: dict[str, Any] = {"decision": decision}
    if comment_id is not None:
        body["comment_id"] = comment_id
    return article.browser.post(url(article, "notes", note_id, "decision"), json=body)


def reviewing_worker(runtime: Runtime, **options: Any) -> Worker:
    """A worker that runs reviews against ``runtime``, as the served application's does."""

    async def handle(context: JobContext) -> JobOutcome:
        return await review_article(context, runtime=runtime)

    return Worker(transaction=runtime.transaction, handlers={REVIEW_ARTICLE: handle}, **options)


def review_jobs(runtime: Runtime, project_id: str) -> list[Job]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(Job)
                .where(Job.kind == REVIEW_ARTICLE, Job.project_id == project_id)
                .order_by(Job.created_at, Job.id)
            )
        )


def job_of(runtime: Runtime, job_id: str) -> Job:
    with runtime.read_transaction() as session:
        return session.get_one(Job, job_id)


async def run_review(runtime: Runtime, article: Article, **body: Any) -> Job:
    """Ask for a review, run it, and the job as it ended."""
    response = ask(article, **body)
    assert response.status_code == 202, response.text
    await reviewing_worker(runtime).run_until_idle()
    return job_of(runtime, response.json()["job_id"])


__all__ = [
    "CLOSING",
    "INTRO",
    "REVIEW",
    "SECOND",
    "SUMMARY",
    "TITLE",
    "article_to_review",
    "ask",
    "decide",
    "events_of",
    "job_of",
    "note",
    "review",
    "review_jobs",
    "reviewing_worker",
    "run_review",
    "say",
    "state",
    "stop",
    "url",
]
