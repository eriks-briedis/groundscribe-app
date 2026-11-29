"""The shapes the comment routes accept and return."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from groundscribe.api.source_schemas import Text
from groundscribe.comments.enums import CommentScope, CommentStatus, DecisionKind, ProposalStatus
from groundscribe.comments.limits import MAX_DECISIONS

#: A bound on what the writer enters, far above any valid value; the rules are in the comments
#: package, which answers with a sentence and the name of the input.
Entered = Annotated[str, Field(max_length=100_000)]


class CommentOut(BaseModel):
    """A comment: what the writer asked the model to do with a passage, or a note on the whole
    article."""

    #: The ``commentId`` of its mark in the document; for a note on the whole article, the id
    #: the web app made for it, which no mark carries.
    id: str
    body: str
    #: The passage as it was when the comment was made; empty for a note on the whole article.
    quote: str
    scope: CommentScope
    status: CommentStatus
    #: Why the last attempt to answer it did not end in an edit; ``null`` if there was none.
    error: str | None
    created_at: datetime
    updated_at: datetime


class EditTargetRange(BaseModel):
    """Text inside one block, as the web app's anchor names it."""

    kind: Literal["range"]
    block_id: str
    #: UTF-16 offsets in the block's plain text.
    start: int
    end: int
    #: The plain text between them.
    quote: str
    #: True when the block is a code block: ``original`` and ``replacement`` of the edit are raw
    #: text, which may hold newlines, and not Markdown.
    code: bool


class EditTargetBlocks(BaseModel):
    """Whole blocks, consecutive in document order."""

    kind: Literal["blocks"]
    block_ids: list[str]
    #: Their plain texts joined by a blank line.
    quote: str
    #: False when they are adjacent siblings: the replacement may be any number of blocks. True
    #: when they are not (list items, a paragraph and a list): the replacement has one Markdown
    #: block for each, in the same order, and each is replaced where it stands, keeping its
    #: kind, attributes and id.
    in_place: bool


EditTarget = Annotated[EditTargetRange | EditTargetBlocks, Field(discriminator="kind")]


class EditProposalOut(BaseModel):
    """An edit the model proposed. The article is changed only when the writer accepts it."""

    id: str
    #: The run that made it.
    job_id: str
    #: The comments it answers.
    comment_ids: list[str]
    #: False for a suggestion about text the comment does not cover.
    in_scope: bool
    target: EditTarget
    #: Markdown of the text it replaces, or raw text when the target is code.
    original: str
    #: Markdown, or raw text when the target is code; empty deletes the text.
    replacement: str
    #: What the model did, or what it could not do because the sources do not say it.
    note: str | None
    #: Figures of the replacement that neither the text, the comment nor the sources shown state.
    unverified_figures: list[str]
    #: The saved revision it was written against.
    revision_ordinal: int
    status: ProposalStatus
    created_at: datetime
    decided_at: datetime | None


class LastEditRun(BaseModel):
    """The newest run of edits that has ended."""

    job_id: str
    status: Literal["succeeded", "failed", "cancelled"]
    finished_at: datetime
    #: Each count is of comments, and a comment is in at most one of them.
    #:
    #: Comments an edit now waits for.
    proposed: int
    #: Comments an edit was stored for that was already out of date: the text changed while
    #: the model wrote it.
    stale: int
    #: Comments left with a sentence saying why there is no edit: the model changed nothing,
    #: its answer could not be used, the passage was too long, or its text was not in the article.
    failed: int
    #: Comments the run did not answer because they changed while it ran: reworded, answered,
    #: removed or deleted.
    skipped: int
    #: Why it stopped, as a sentence for the writer; ``null`` unless it failed.
    error: str | None


class EditRun(BaseModel):
    """Where writing edits stands."""

    #: A run that is waiting or running.
    running_job_id: str | None
    last: LastEditRun | None


class CommentList(BaseModel):
    """The comments in the article, the edits proposed for them, and the state of the run."""

    #: Oldest first.
    comments: list[CommentOut]
    #: Waiting, accepted or out of date, oldest first. A rejected edit is not listed.
    proposals: list[EditProposalOut]
    run: EditRun


class PutCommentRequest(BaseModel):
    #: What the model should do with the passage, or with the article; 1 to 2,000 characters
    #: once trimmed.
    body: Entered
    #: The passage as selected. Kept only when the comment is made. Empty or left out for a note
    #: on the whole article.
    quote: Entered = ""
    #: What the comment is about. It cannot be changed once the comment is made.
    scope: CommentScope = CommentScope.SELECTION


class FixCommentsRequest(BaseModel):
    #: The comments to answer, or ``null`` for every comment that is waiting.
    comment_ids: Annotated[list[Text], Field(max_length=1_000)] | None = None


class FixStarted(BaseModel):
    """The job to follow, at ``GET /jobs/{job_id}/events``."""

    job_id: str


class ProposalDecision(BaseModel):
    proposal_id: Text
    decision: DecisionKind


class ProposalDecisions(BaseModel):
    decisions: Annotated[list[ProposalDecision], Field(min_length=1, max_length=MAX_DECISIONS)]


__all__ = [
    "CommentList",
    "CommentOut",
    "EditProposalOut",
    "EditRun",
    "EditTarget",
    "EditTargetBlocks",
    "EditTargetRange",
    "FixCommentsRequest",
    "FixStarted",
    "LastEditRun",
    "ProposalDecision",
    "ProposalDecisions",
    "PutCommentRequest",
]
