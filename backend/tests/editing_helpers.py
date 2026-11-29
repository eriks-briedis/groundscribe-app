"""What the comment and edit tests share: marked articles, the routes as called, and a worker."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from checking_helpers import PASSED_LINE, started
from claim_helpers import Article
from document_helpers import block_id, comment, doc, heading, paragraph, text
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.models import Comment, EditProposal, EditProposalComment
from groundscribe.document import Document
from groundscribe.editing.job import propose_edits
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.models import Job, JobEvent
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.llm.fake import FakeLLMClient

#: What the model is scripted under: the call key of the template.
PROPOSE = "propose_edits"

FIRST = "00000000-0000-4000-8000-000000000001"
SECOND = "00000000-0000-4000-8000-000000000002"
THIRD = "00000000-0000-4000-8000-000000000003"

SENTENCE = "We ran the suite and 6 of 10 tests passed"
TITLE = "Notes on a failed retrieval eval"
LAST = "The reranker was off for this run."


def marked(*ids: str, sentence: str = SENTENCE) -> Document:
    """A title, a paragraph that marks ``sentence`` with each comment in ``ids``, and a last one."""
    marks = [comment(comment_id) for comment_id in ids]
    return doc(
        heading(1, TITLE),
        paragraph(2, "Intro. ", text(sentence, *marks), ". Closing words."),
        paragraph(3, LAST),
    )


def comment_url(article: Article, *tail: str) -> str:
    return "/".join([f"/projects/{article.id}", *tail])


def put(
    article: Article,
    comment_id: str = FIRST,
    body: str = "Make this shorter.",
    quote: str = SENTENCE,
) -> ClientResponse:
    return article.browser.put(
        comment_url(article, "comments", comment_id), json={"body": body, "quote": quote}
    )


def listing(article: Article) -> dict[str, Any]:
    response = article.browser.get(comment_url(article, "comments"))
    assert response.status_code == 200, response.text
    return dict(response.json())


def fix(article: Article, ids: Sequence[str] | None = None) -> ClientResponse:
    return article.browser.post(
        comment_url(article, "comments", "fix"),
        json={"comment_ids": None if ids is None else list(ids)},
    )


def decide(article: Article, *decisions: tuple[str, str]) -> ClientResponse:
    return article.browser.post(
        comment_url(article, "proposals", "decisions"),
        json={"decisions": [{"proposal_id": i, "decision": d} for i, d in decisions]},
    )


def comment_status(article: Article, comment_id: str = FIRST) -> dict[str, Any]:
    (found,) = [item for item in listing(article)["comments"] if item["id"] == comment_id]
    return dict(found)


def answer(
    replacement: str,
    note: str | None = None,
    elsewhere: Sequence[dict[str, str]] = (),
) -> dict[str, Any]:
    """What the model returns for a passage."""
    return {"replacement": replacement, "note": note, "elsewhere": list(elsewhere)}


def elsewhere(
    quote: str, replacement: str, reason: str = "It repeats the change."
) -> dict[str, str]:
    return {"quote": quote, "replacement": replacement, "reason": reason}


def editing_worker(runtime: Runtime, **options: Any) -> Worker:
    """A worker that runs edits against ``runtime``, as the served application's does."""

    async def handle(context: JobContext) -> JobOutcome:
        return await propose_edits(context, runtime=runtime)

    return Worker(transaction=runtime.transaction, handlers={PROPOSE_EDITS: handle}, **options)


def edit_jobs(runtime: Runtime, project_id: str) -> list[Job]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(Job)
                .where(Job.kind == PROPOSE_EDITS, Job.project_id == project_id)
                .order_by(Job.created_at, Job.id)
            )
        )


def events_of(runtime: Runtime, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    with runtime.read_transaction() as session:
        rows = session.scalars(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.sequence)
        )
        return [(row.type, row.payload) for row in rows]


async def commented(
    browser: Browser, runtime: Runtime, document: Document | None = None, *ids: str
) -> Article:
    """An article with a saved connection and the eval notes as its source, and the comments
    ``ids`` made on the marked sentence."""
    article = await started(browser, runtime, document or marked(*(ids or (FIRST,))))
    for comment_id in ids or (FIRST,):
        assert put(article, comment_id).status_code == 201
    return article


async def edit(runtime: Runtime, article: Article, ids: Sequence[str] | None = None) -> Job:
    """Ask for edits, run them, and the job as it ended."""
    response = fix(article, ids)
    assert response.status_code == 202, response.text
    await editing_worker(runtime).run_until_idle()
    (job,) = [
        found for found in edit_jobs(runtime, article.id) if found.id == response.json()["job_id"]
    ]
    return job


def propose(
    runtime: Runtime,
    article: Article,
    *comment_ids: str,
    proposal_id: str = "proposal0001",
    in_scope: bool = True,
    status: ProposalStatus = ProposalStatus.PENDING,
    comment_status: CommentStatus | None = CommentStatus.PROPOSED,
    job_id: str = "job-1",
) -> str:
    """A proposal for the comments, stored the way a run stores one; its id.

    ``comment_status`` is what the comments are left as, ``None`` to leave them alone.
    """
    with runtime.transaction() as session:
        session.add(
            EditProposal(
                id=proposal_id,
                project_id=article.id,
                job_id=job_id,
                in_scope=in_scope,
                target={
                    "kind": "range",
                    "block_id": block_id(2),
                    "start": 7,
                    "end": 7 + len(SENTENCE),
                    "quote": SENTENCE,
                },
                original=SENTENCE,
                replacement="6 of 10 tests passed",
                note=None,
                unverified_figures=[],
                revision_ordinal=1,
                status=status,
                created_at=runtime.clock(),
            )
        )
        session.flush()
        for comment_id in comment_ids:
            session.add(
                EditProposalComment(
                    proposal_id=proposal_id, comment_id=comment_id, project_id=article.id
                )
            )
            if comment_status is not None:
                row = session.get_one(Comment, (article.id, comment_id))
                row.status = comment_status
    return proposal_id


def proposal_rows(runtime: Runtime) -> dict[str, ProposalStatus]:
    """Every stored proposal's status, whether it is shown or not."""
    with runtime.read_transaction() as session:
        return {row.id: row.status for row in session.scalars(select(EditProposal))}


def script(client: FakeLLMClient, *answers: dict[str, Any]) -> None:
    for each in answers:
        client.script_response(PROPOSE, each)


__all__ = [
    "FIRST",
    "LAST",
    "PASSED_LINE",
    "PROPOSE",
    "SECOND",
    "SENTENCE",
    "THIRD",
    "TITLE",
    "answer",
    "block_id",
    "comment_status",
    "comment_url",
    "commented",
    "decide",
    "edit",
    "edit_jobs",
    "editing_worker",
    "elsewhere",
    "events_of",
    "fix",
    "listing",
    "marked",
    "proposal_rows",
    "propose",
    "put",
    "script",
]
