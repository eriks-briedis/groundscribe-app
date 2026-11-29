"""What the revision tests share: an article with notes on the whole of it, the routes as called,
a scripted streaming model, and a worker."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from checking_helpers import events_of, started
from claim_helpers import Article
from document_helpers import doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.comments.models import Comment
from groundscribe.document import Document
from groundscribe.document.markdown import document_markdown
from groundscribe.jobs.models import Job
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.revising.job import revise_article
from groundscribe.revising.waiting import REVISE_ARTICLE
from streaming_helpers import StreamingClient

#: What the model is scripted under: the call key of the template.
REVISE = "revise_article"

NOTE_ONE = "00000000-0000-4000-8000-0000000000a1"
NOTE_TWO = "00000000-0000-4000-8000-0000000000a2"
NOTE_THREE = "00000000-0000-4000-8000-0000000000a3"

TITLE = "Notes on a failed retrieval eval"
INTRO = "We ran the suite and 6 of 10 tests passed."
SECOND = "All four failures are multi-hop questions."
CLOSING = "The reranker was on for this run."


def article_document() -> Document:
    """A title and three paragraphs."""
    return doc(
        heading(1, TITLE),
        paragraph(2, INTRO),
        paragraph(3, SECOND),
        paragraph(4, CLOSING),
    )


#: The article as the model is shown it.
ARTICLE_MARKDOWN = document_markdown(article_document())

#: What the model answers: the closing paragraph is moved up, nothing else is touched.
REVISED = f"# {TITLE}\n\n{CLOSING}\n\n{INTRO}\n\n{SECOND}"
NOTE = "I moved the line about the reranker to the top."
ANSWER = f"{REVISED}\n===NOTE===\n{NOTE}\n"


async def article_with_notes(
    browser: Browser, runtime: Runtime, *ids: str, document: Document | None = None
) -> Article:
    """An article with a saved connection and the eval notes as its source, and a note on the
    whole of it made for each of ``ids`` (the first by default)."""
    article = await started(browser, runtime, document or article_document())
    for note_id in ids or (NOTE_ONE,):
        assert put_note(article, note_id).status_code == 201
    return article


def put_note(
    article: Article,
    note_id: str = NOTE_ONE,
    body: str = "Put the reranker first.",
    **extra: Any,
) -> ClientResponse:
    return article.browser.put(
        f"/projects/{article.id}/comments/{note_id}",
        json={"body": body, "scope": "article", **extra},
    )


def ask(article: Article, ids: Sequence[str] | None = None) -> ClientResponse:
    return article.browser.post(
        f"/projects/{article.id}/revision",
        json={"comment_ids": None if ids is None else list(ids)},
    )


def state(article: Article) -> dict[str, Any]:
    response = article.browser.get(f"/projects/{article.id}/revision")
    assert response.status_code == 200, response.text
    return dict(response.json())


def decide(article: Article, job_id: str, decision: str) -> ClientResponse:
    return article.browser.post(
        f"/projects/{article.id}/revision/decision", json={"job_id": job_id, "decision": decision}
    )


def stop(article: Article) -> ClientResponse:
    return article.browser.delete(f"/projects/{article.id}/revision")


def notes_of(article: Article) -> dict[str, dict[str, Any]]:
    """The comments the article lists, by id."""
    response = article.browser.get(f"/projects/{article.id}/comments")
    assert response.status_code == 200, response.text
    return {item["id"]: item for item in response.json()["comments"]}


def status_of(article: Article, note_id: str = NOTE_ONE) -> str:
    return str(notes_of(article)[note_id]["status"])


def revising_worker(runtime: Runtime, **options: Any) -> Worker:
    """A worker that runs revisions against ``runtime``, as the served application's does."""

    async def handle(context: JobContext) -> JobOutcome:
        return await revise_article(context, runtime=runtime)

    return Worker(transaction=runtime.transaction, handlers={REVISE_ARTICLE: handle}, **options)


def revision_jobs(runtime: Runtime, project_id: str) -> list[Job]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(Job)
                .where(Job.kind == REVISE_ARTICLE, Job.project_id == project_id)
                .order_by(Job.created_at, Job.id)
            )
        )


def job_of(runtime: Runtime, job_id: str) -> Job:
    with runtime.read_transaction() as session:
        return session.get_one(Job, job_id)


async def revise(runtime: Runtime, article: Article, ids: Sequence[str] | None = None) -> Job:
    """Ask for a revision, run it, and the job as it ended."""
    response = ask(article, ids)
    assert response.status_code == 202, response.text
    await revising_worker(runtime).run_until_idle()
    return job_of(runtime, response.json()["job_id"])


def say(client: StreamingClient, text: str = ANSWER, size: int = 40) -> None:
    """Script the model to write ``text`` in pieces of ``size`` characters."""
    client.script_stream(
        REVISE,
        *(text[start : start + size] for start in range(0, len(text), size)),
        stop_reason="stop",
    )


def deltas(runtime: Runtime, job_id: str) -> list[str]:
    return [body["text"] for name, body in events_of(runtime, job_id) if name == "revision.delta"]


def comment_rows(runtime: Runtime, project_id: str) -> dict[str, Comment]:
    with runtime.read_transaction() as session:
        rows = session.scalars(select(Comment).where(Comment.project_id == project_id))
        return {row.id: row for row in rows}


__all__ = [
    "ANSWER",
    "ARTICLE_MARKDOWN",
    "CLOSING",
    "INTRO",
    "NOTE",
    "NOTE_ONE",
    "NOTE_THREE",
    "NOTE_TWO",
    "REVISE",
    "REVISED",
    "SECOND",
    "TITLE",
    "article_document",
    "article_with_notes",
    "ask",
    "comment_rows",
    "decide",
    "deltas",
    "events_of",
    "job_of",
    "notes_of",
    "put_note",
    "revise",
    "revising_worker",
    "revision_jobs",
    "say",
    "state",
    "status_of",
    "stop",
]
