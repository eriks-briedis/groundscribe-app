"""The shapes the routes for revising the whole article accept and return."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from groundscribe.api.source_schemas import Text
from groundscribe.revising.waiting import RevisionDecision


class StartArticleRevisionRequest(BaseModel):
    """Which notes on the whole article the revision answers."""

    #: The notes to answer, or ``null`` for every note that is waiting.
    comment_ids: Annotated[list[Text], Field(max_length=1_000)] | None = None


class ArticleRevisionStarted(BaseModel):
    """The job to follow, at ``GET /jobs/{job_id}/events``."""

    job_id: str


class ArticleRevisionOut(BaseModel):
    """A revision of the whole article that the writer has not decided on."""

    job_id: str
    #: The notes it answers, oldest first.
    comment_ids: list[str]
    #: The whole article as Markdown. The article is changed only when the writer accepts it.
    markdown: str
    words: int
    #: What the model says it did, or what it could not do; ``null`` if it said nothing.
    note: str | None
    #: Figures of the revision that neither the article, the notes nor the sources shown state.
    unverified_figures: list[str]
    #: The saved revision of the article it was written from.
    revision_ordinal: int
    #: How many sources had text sent to the model.
    sources_used: int
    #: Not all of the text of the sources fitted.
    sources_cut: bool
    finished_at: datetime


class LastRevisionRun(BaseModel):
    """How the newest revision that has ended ended."""

    job_id: str
    status: Literal["succeeded", "failed", "cancelled"]
    finished_at: datetime
    #: Why it stopped, as a sentence for the writer; ``null`` unless it failed.
    error: str | None


class ArticleRevisionState(BaseModel):
    """Where revising the article stands."""

    #: A revision that is waiting or running.
    running_job_id: str | None
    #: A finished revision the writer has not decided on.
    waiting: ArticleRevisionOut | None
    last: LastRevisionRun | None


class ArticleRevisionDecisionRequest(BaseModel):
    """What the writer decided about the revision that was waiting."""

    job_id: Text
    decision: RevisionDecision


__all__ = [
    "ArticleRevisionDecisionRequest",
    "ArticleRevisionOut",
    "ArticleRevisionStarted",
    "ArticleRevisionState",
    "LastRevisionRun",
    "StartArticleRevisionRequest",
]
