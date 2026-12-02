"""Storing what a run found, without overwriting what the writer did meanwhile.

A run reads the article and the comments at one moment and writes minutes
later. Every group is therefore written under the article's lock and only if
what it rests on is still there: the comments as they were read (waiting, with
the same words, their mark in the article), and the text at its place. A group
whose comments changed is not recorded. A proposal is placed where the comments'
marks are in the document as it is now, provided the text there is the text the
model read, so words typed earlier in the same paragraph do not spoil it. A
proposal for text that changed is recorded as out of date, never forced, and a
suggestion for text that changed is dropped.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto

from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.ledger import CommentLedger
from groundscribe.comments.models import (
    Comment,
    EditProposal,
    EditProposalComment,
    RangeTarget,
    Target,
)
from groundscribe.comments.proposals import ProposalLedger
from groundscribe.document import Document, blocks
from groundscribe.document.utf16 import utf16_length, utf16_slice
from groundscribe.editing.errors import no_change
from groundscribe.editing.material import Article as ArticleText
from groundscribe.editing.material import Material, passage_of
from groundscribe.editing.scopes import Group, scope_of_comments
from groundscribe.editing.snapshot import CommentView, Snapshot
from groundscribe.editing.verify import Verified, target_of
from groundscribe.projects.models import Article
from groundscribe.projects.revisions import RevisionLog
from groundscribe.storage.blob_store import BlobStorage


class Result(Enum):
    #: A proposal waits for the writer.
    PROPOSED = auto()
    #: The text changed since it was read, so the proposal is out of date.
    STALE = auto()
    #: Nothing to propose for the comments.
    NO_CHANGE = auto()
    #: The comments are not what the run read, so nothing was recorded.
    SKIPPED = auto()


@dataclass(frozen=True)
class Outcome:
    result: Result
    #: The proposals recorded, suggestions included.
    proposal_ids: tuple[str, ...] = ()
    #: The comments they answer.
    comment_ids: tuple[str, ...] = ()
    #: Suggestions that were not recorded because their text changed.
    dropped: int = 0


class Recorder:
    """Writes the results of one run, a group at a time, in the transaction it is given."""

    def __init__(
        self,
        session: Session,
        snapshot: Snapshot,
        *,
        job_id: str,
        blobs: BlobStorage,
        now: datetime,
    ) -> None:
        self._session = session
        self._snapshot = snapshot
        self._job_id = job_id
        self._blobs = blobs
        self._now = now
        self._comments = CommentLedger(session)
        self._proposals = ProposalLedger(session)

    def record(
        self, group: Group, material: Material, verified: Verified, target: Target
    ) -> Outcome:
        """Store the proposal for ``group`` and the suggestions that came with it."""
        article = self._locked_article()
        rows = None if article is None else self._unchanged(article, group.comments)
        if article is None or rows is None:
            return Outcome(Result.SKIPPED)
        texts = _Texts(self._session, article, self._blobs)
        for comment in rows:
            self._supersede(article, comment)
        answer = self._answer(article, rows, material, verified, target, texts)
        suggestions, dropped = self._suggestions(article, rows, verified, texts)
        made = [*([] if answer is None else [answer]), *suggestions]
        proposal_ids = tuple(proposal.id for proposal in made)
        ids = tuple(comment.id for comment in group.comments)
        if answer is None:
            return Outcome(Result.NO_CHANGE, proposal_ids, ids if made else (), dropped)
        status = Result.STALE if answer.status is ProposalStatus.STALE else Result.PROPOSED
        return Outcome(status, proposal_ids, ids, dropped)

    def _answer(
        self,
        article: Article,
        comments: list[Comment],
        material: Material,
        verified: Verified,
        target: Target,
        texts: _Texts,
    ) -> EditProposal | None:
        """The proposal for the passage, or ``None`` and the comments told that nothing changes.

        It is stored out of date when the text at the comments' marks is not the text the
        model read; its target is then where the model read it.
        """
        if verified.replacement is None:
            self._comments_become(comments, CommentStatus.PENDING, no_change(verified.note))
            return None
        placed = texts.where_now(comments, material)
        proposal = self._add(
            article,
            comments,
            in_scope=True,
            target=target if placed is None else placed,
            original=material.original,
            replacement=verified.replacement,
            note=verified.note,
            figures=verified.unverified_figures,
        )
        if placed is not None:
            self._comments_become(comments, CommentStatus.PROPOSED, None)
        else:
            self._proposals.mark_stale(proposal, self._now)
        return proposal

    def _suggestions(
        self, article: Article, comments: list[Comment], verified: Verified, texts: _Texts
    ) -> tuple[list[EditProposal], int]:
        """The suggestions whose text is still where it was read, and how many were dropped."""
        kept = [
            self._add(
                article,
                comments,
                in_scope=False,
                target=suggestion.target,
                original=suggestion.original,
                replacement=suggestion.replacement,
                note=suggestion.reason,
                figures=suggestion.unverified_figures,
            )
            for suggestion in verified.suggestions
            if texts.holds(suggestion.target)
        ]
        return kept, len(verified.suggestions) - len(kept)

    def fail(self, comments: Sequence[CommentView], sentence: str) -> int:
        """Tell the comments, those still as the run read them, why there is no edit for them.

        Returns how many were told.
        """
        article = self._locked_article()
        rows = [] if article is None else self._still(article, comments)
        self._comments_become(rows, CommentStatus.PENDING, sentence)
        return len(rows)

    def _locked_article(self) -> Article | None:
        article = self._session.get(Article, self._snapshot.article_id)
        if article is not None:
            self._comments.lock(article)
        return article

    def _unchanged(self, article: Article, views: Sequence[CommentView]) -> list[Comment] | None:
        """The comments as rows, if every one is still as the run read it; otherwise ``None``."""
        rows = self._still(article, views)
        return rows if len(rows) == len(views) else None

    def _still(self, article: Article, views: Sequence[CommentView]) -> list[Comment]:
        """The comments that are still waiting, in the article, with the same words as when the
        run read them."""
        found = (self._session.get(Comment, (article.id, view.id)) for view in views)
        return [
            row
            for row, view in zip(found, views, strict=True)
            if row is not None
            and row.status is CommentStatus.PENDING
            and row.body == view.body
            and row.detached_at is None
        ]

    def _supersede(self, article: Article, comment: Comment) -> None:
        """Reject what an earlier run left for the comment that this run answers anew: its
        suggestions that wait, and an edit of its own that went out of date."""
        for proposal in self._proposals.of_comment(
            article, comment.id, [ProposalStatus.PENDING, ProposalStatus.STALE]
        ):
            if proposal.status is ProposalStatus.STALE or not proposal.in_scope:
                self._proposals.reject(proposal, self._now)

    def _add(
        self,
        article: Article,
        comments: Iterable[Comment],
        *,
        in_scope: bool,
        target: Target,
        original: str,
        replacement: str,
        note: str | None,
        figures: Sequence[str],
    ) -> EditProposal:
        proposal = EditProposal(
            id=uuid.uuid4().hex,
            article_id=article.id,
            job_id=self._job_id,
            in_scope=in_scope,
            target=dict(target),
            original=original,
            replacement=replacement,
            note=note,
            unverified_figures=list(figures),
            revision_ordinal=self._snapshot.article.revision_ordinal,
            status=ProposalStatus.PENDING,
            created_at=self._now,
        )
        self._session.add(proposal)
        self._session.add_all(
            EditProposalComment(
                proposal_id=proposal.id, comment_id=comment.id, article_id=article.id
            )
            for comment in comments
        )
        self._session.flush()
        return proposal

    def _comments_become(
        self, comments: Iterable[Comment], status: CommentStatus, error: str | None
    ) -> None:
        for comment in comments:
            comment.status = status
            comment.error = error
            comment.updated_at = self._now


class _Texts:
    """The text of the article's blocks as it is now, to see whether a place still holds."""

    def __init__(self, session: Session, article: Article, blobs: BlobStorage) -> None:
        revisions = RevisionLog(session, blobs)
        self._document: Document = revisions.document(revisions.head(article))
        self._by_id = {block.id: block.text for block in blocks(self._document)}

    def where_now(self, comments: Sequence[Comment], material: Material) -> Target | None:
        """Where the passage of the comments is in the article now, if its text is still the text
        the model read; otherwise ``None``.

        Read from the comments' marks, not from the offsets the run read, so text added
        earlier in the same block moves the passage and does not spoil the edit.
        """
        scope = scope_of_comments(self._document, [comment.id for comment in comments])
        if scope is None:
            return None
        text = ArticleText.read(self._document, (), ())
        if text.in_a_table(scope):
            return None
        now = passage_of(text, scope)
        if (now.kind, now.quote, now.in_place) != (
            material.kind,
            material.quote,
            material.in_place,
        ):
            return None
        if scope.last - scope.first + 1 != max(material.block_count, 1):
            return None
        return target_of(text, scope, now.quote)

    def holds(self, target: RangeTarget) -> bool:
        """Whether the text a suggestion quotes is still where its target says."""
        text = self._by_id.get(target["block_id"])
        if text is None or target["end"] > utf16_length(text):
            return False
        try:
            return utf16_slice(text, target["start"], target["end"]) == target["quote"]
        except ValueError:
            return False


__all__ = ["Outcome", "Recorder", "Result"]
