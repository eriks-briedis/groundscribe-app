"""What the checking tests share: a scripted model, an article with a source, and a worker."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from claim_helpers import CLAIM, OTHER, Article
from connection_helpers import saved
from document_helpers import claimed, doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.checking.job import check_claims
from groundscribe.checking.request import CHECK_CLAIMS
from groundscribe.document import Document
from groundscribe.jobs.models import Job, JobEvent
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.protocol import LLMRequest, LLMResponse
from source_helpers import extraction_worker, replace, source, uploaded

#: The source of the acceptance case: three passages, at lines 1, 3 and 5.
EVAL_NOTES = (
    "Suite: retrieval-v2. 6 of 10 tests passed.\n\n"
    "Failed: Q3, Q5, Q8, Q9. All four are multi-hop.\n\n"
    "Reranker was on for this run.\n"
)
PASSED_LINE = "Suite: retrieval-v2. 6 of 10 tests passed."
RERANKER_LINE = "Reranker was on for this run."

PASSED = "6 of 10 tests passed"
RERANKER_OFF = "The reranker was off for this run"
LATENCY = "Latency stayed under 200 ms at the 95th percentile"
OPINION = "I read that as a decent first result"

DETECT = "detect_claims"
CHECK = "check_claims"


def verdict(claim: str, kind: str = "factual", **fields: Any) -> dict[str, Any]:
    """One verdict as a model would return it: ``not_supported`` unless said otherwise."""
    return {
        "claim": claim,
        "verdict": "not_supported",
        "passage": None,
        "quote": None,
        "reason": "The sources give the pass count but no latency figure.",
        "kind": kind,
    } | fields


def supports(
    claim: str, passage: str | None = "P1", quote: str | None = PASSED, **fields: Any
) -> dict[str, Any]:
    return verdict(
        claim,
        **{
            "verdict": "supported",
            "passage": passage,
            "quote": quote,
            "reason": "The source reports the same count.",
        }
        | fields,
    )


def contradicts(
    claim: str, passage: str = "P1", quote: str = PASSED, **fields: Any
) -> dict[str, Any]:
    return verdict(
        claim,
        **{
            "verdict": "contradicted",
            "passage": passage,
            "quote": quote,
            "reason": "The source reports a different count.",
        }
        | fields,
    )


def detected(*quotes: tuple[str, str]) -> dict[str, Any]:
    """What the detection call returns for ``(block_id, quote)`` pairs."""
    return {"claims": [{"block_id": block, "quote": quote} for block, quote in quotes]}


def nothing_new(client: FakeLLMClient, calls: int = 1) -> None:
    """Script detection calls that find no assertion."""
    for _ in range(calls):
        client.script_response(DETECT, detected())


def answer(client: FakeLLMClient, *verdicts: dict[str, Any]) -> None:
    """Script the next verdict call."""
    client.script_response(CHECK, {"verdicts": list(verdicts)})


class HookedClient(FakeLLMClient):
    """A fake that runs ``hook`` with each request before answering it: a model that takes time."""

    def __init__(self, hook: Callable[[LLMRequest], None]) -> None:
        super().__init__()
        self._hook = hook

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self._hook(request)
        return await super().complete(request)


def serve(monkeypatch: pytest.MonkeyPatch, client: FakeLLMClient) -> None:
    """Make every saved connection call ``client``, and no endpoint."""
    monkeypatch.setattr(
        "groundscribe.connections.targets.build_client", lambda api_type, **settings: client
    )


def checking_worker(runtime: Runtime, **options: Any) -> Worker:
    """A worker that runs checks against ``runtime``, as the served application's does."""

    async def handle(context: JobContext) -> JobOutcome:
        return await check_claims(context, runtime=runtime)

    return Worker(transaction=runtime.transaction, handlers={CHECK_CLAIMS: handle}, **options)


def two_sentences() -> Document:
    """A heading, a paragraph of two claims' sentences with the figures, and an opinion."""
    return doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(2, f"We ran the suite and {PASSED}. {RERANKER_OFF}. {OPINION}."),
    )


async def add_source(
    article: Article, name: str = "eval-run-notes.md", data: bytes = EVAL_NOTES.encode()
) -> dict[str, Any]:
    """A source added and read, from a test that is already running a loop."""
    added = uploaded(article.browser, article.project_id, name, data)
    await extraction_worker(article.runtime).run_until_idle()
    return source(article.browser, article.project_id, added["id"])


async def replace_source(
    article: Article, found: dict[str, Any], data: bytes, name: str = "eval-run-notes.md"
) -> None:
    assert replace(article.browser, article.project_id, found["id"], name, data).status_code == 201
    await extraction_worker(article.runtime).run_until_idle()


async def started(browser: Browser, runtime: Runtime, document: Document | None = None) -> Article:
    """An article with a saved model connection and ``eval-run-notes.md`` as its source."""
    saved(browser)
    article = Article(browser, runtime, document)
    await add_source(article)
    return article


def ask(article: Article, scope: str = "all", **body: Any) -> ClientResponse:
    return article.browser.post(f"{article.path}/claims/check", json={"scope": scope, **body})


def jobs(runtime: Runtime, article_id: str) -> list[Job]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(Job)
                .where(Job.kind == CHECK_CLAIMS, Job.article_id == article_id)
                .order_by(Job.created_at, Job.id)
            )
        )


def events_of(runtime: Runtime, job_id: str) -> list[tuple[str, dict[str, Any]]]:
    with runtime.read_transaction() as session:
        rows = session.scalars(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.sequence)
        )
        return [(row.type, row.payload) for row in rows]


async def check(runtime: Runtime, article: Article, scope: str = "all", **body: Any) -> Job:
    """Ask for a check, run it, and the job as it ended."""
    response = ask(article, scope, **body)
    assert response.status_code == 202, response.text
    await checking_worker(runtime).run_until_idle()
    (job,) = [found for found in jobs(runtime, article.id) if found.id == response.json()["job_id"]]
    return job


__all__ = [
    "CHECK",
    "CLAIM",
    "DETECT",
    "EVAL_NOTES",
    "LATENCY",
    "OPINION",
    "OTHER",
    "PASSED",
    "PASSED_LINE",
    "RERANKER_LINE",
    "RERANKER_OFF",
    "HookedClient",
    "add_source",
    "answer",
    "ask",
    "check",
    "checking_worker",
    "claimed",
    "contradicts",
    "detected",
    "events_of",
    "jobs",
    "nothing_new",
    "replace_source",
    "serve",
    "started",
    "supports",
    "two_sentences",
    "verdict",
]
