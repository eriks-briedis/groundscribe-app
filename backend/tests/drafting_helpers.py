"""What the drafting tests share: a scripted streaming model, sources, and a worker."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from checking_helpers import EVAL_NOTES, events_of, serve
from groundscribe.app.runtime import Runtime
from groundscribe.drafting.brief import DRAFT_ARTICLE
from groundscribe.drafting.job import draft_article
from groundscribe.jobs.models import Job
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from project_helpers import article_path, create_project
from source_helpers import extraction_worker, source, uploaded
from streaming_helpers import StreamingClient

DRAFT = "draft_article"

TITLE = "Notes on a failed retrieval eval"
#: What a model answers for the eval notes: a title, a section, and figures from the source.
ARTICLE = (
    f"# {TITLE}\n\n"
    "## What ran\n\n"
    "The suite retrieval-v2 ran 10 tests and 6 of 10 tests passed.\n\n"
    "## What failed\n\n"
    "Q3, Q5, Q8 and Q9 failed. All four are multi-hop.\n"
)


def article_id_of(project: Mapping[str, Any]) -> str:
    """The id of the project's first article, which the drafts of a test are for."""
    return str(project["article"]["id"])


def ask(
    browser: Browser,
    project: Mapping[str, Any],
    *,
    article: Mapping[str, Any] | None = None,
    **body: Any,
) -> ClientResponse:
    """Ask for a draft of the project's first article, or of ``article``."""
    return browser.post(f"{article_path(project, article)}/draft", json=body)


def state(
    browser: Browser, project: Mapping[str, Any], article: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    response = browser.get(f"{article_path(project, article)}/draft")
    assert response.status_code == 200, response.text
    return dict(response.json())


def drafting_worker(runtime: Runtime, **options: Any) -> Worker:
    """A worker that runs drafts against ``runtime``, as the served application's does."""

    async def handle(context: JobContext) -> JobOutcome:
        return await draft_article(context, runtime=runtime)

    return Worker(transaction=runtime.transaction, handlers={DRAFT_ARTICLE: handle}, **options)


def jobs(runtime: Runtime, article_id: str) -> list[Job]:
    with runtime.read_transaction() as session:
        return list(
            session.scalars(
                select(Job)
                .where(Job.kind == DRAFT_ARTICLE, Job.article_id == article_id)
                .order_by(Job.created_at, Job.id)
            )
        )


def job_of(runtime: Runtime, job_id: str) -> Job:
    with runtime.read_transaction() as session:
        return session.get_one(Job, job_id)


async def add_source(
    runtime: Runtime,
    browser: Browser,
    project_id: str,
    name: str = "eval-run-notes.md",
    data: bytes = EVAL_NOTES.encode(),
    *,
    role: str | None = None,
    read: bool = True,
) -> dict[str, Any]:
    """A source added, and read unless ``read`` is false, from a test already running a loop."""
    added = uploaded(browser, project_id, name, data, **({"role": role} if role else {}))
    if read:
        await extraction_worker(runtime).run_until_idle()
    return source(browser, project_id, added["id"])


def new_project(browser: Browser) -> dict[str, Any]:
    return create_project(browser, title=TITLE)


async def draft(
    runtime: Runtime,
    browser: Browser,
    project: Mapping[str, Any],
    *,
    article: Mapping[str, Any] | None = None,
    **body: Any,
) -> Job:
    """Ask for a draft, run it, and the job as it ended."""
    response = ask(browser, project, article=article, **body)
    assert response.status_code == 202, response.text
    await drafting_worker(runtime).run_until_idle()
    return job_of(runtime, response.json()["job_id"])


def say(client: StreamingClient, text: str = ARTICLE, size: int = 40) -> None:
    """Script the model to write ``text`` in pieces of ``size`` characters."""
    client.script_stream(
        DRAFT,
        *(text[start : start + size] for start in range(0, len(text), size)),
        stop_reason="stop",
    )


def deltas(runtime: Runtime, job_id: str) -> list[str]:
    return [body["text"] for name, body in events_of(runtime, job_id) if name == "draft.delta"]


__all__ = [
    "ARTICLE",
    "DRAFT",
    "TITLE",
    "add_source",
    "article_id_of",
    "ask",
    "deltas",
    "draft",
    "drafting_worker",
    "events_of",
    "job_of",
    "jobs",
    "new_project",
    "say",
    "serve",
    "state",
]
