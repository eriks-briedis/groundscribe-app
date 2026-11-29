"""The comments of a project, as their owner changes them.

Bound to a session; never commits. A comment is made and edited by the web app
with a ``PUT`` that names it by the id it put in the document, so making and
editing are one operation here. A note on the whole article has no mark in the
document, but is made and edited the same way, by an id the web app chose. Whoever
changes a comment takes the project's row lock first, as a save does, so a change
cannot interleave with the save that reconciles the comments with the document.
"""

from __future__ import annotations

import re
from datetime import datetime

from sqlalchemy import ColumnElement, delete, func, select, true
from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentScope, CommentStatus, ProposalStatus
from groundscribe.comments.errors import (
    BodyTooLong,
    CommentApplied,
    EmptyBody,
    NoSuchComment,
    NotAnId,
    NoteApplied,
    QuoteOfArticleNote,
    ScopeChanged,
    TooManyComments,
)
from groundscribe.comments.limits import (
    MAX_BODY_CHARS,
    MAX_COMMENTS_KEPT,
    MAX_COMMENTS_PER_PROJECT,
    MAX_QUOTE_CHARS,
)
from groundscribe.comments.models import Comment, EditProposalComment
from groundscribe.comments.proposals import ProposalLedger
from groundscribe.db import lock_row
from groundscribe.projects.models import Project
from groundscribe.revising.waiting import WaitingRevisions

#: A comment id: a UUID in lower case, as the editor writes it.
COMMENT_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


class CommentLedger:
    """Comments as the owner of their project sees them."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._proposals = ProposalLedger(session)
        self._revisions = WaitingRevisions(session)

    def lock(self, project: Project) -> None:
        """Take the project's row lock, and read its row again."""
        lock_row(self._session, project)

    def get(self, project: Project, comment_id: str) -> Comment:
        comment = self._session.get(Comment, (project.id, comment_id))
        if comment is None:
            raise NoSuchComment()
        return comment

    def live(self, project: Project) -> list[Comment]:
        """The comments whose mark is in the article, and the notes on the whole article,
        oldest first."""
        return list(
            self._session.scalars(
                select(Comment)
                .where(Comment.project_id == project.id, Comment.detached_at.is_(None))
                .order_by(Comment.created_at, Comment.id)
            )
        )

    def put(
        self,
        project: Project,
        comment_id: str,
        body: str,
        quote: str,
        now: datetime,
        *,
        scope: CommentScope = CommentScope.SELECTION,
    ) -> tuple[Comment, bool]:
        """Make the comment, or change its words; whether it was made.

        A comment keeps the quote it was made with, and its scope: a note on the whole
        article has no quote and cannot become a comment on a passage. Changing the
        words of one that has proposals waiting rejects them, and changing those of a
        note that a revision waiting answers discards the revision: they answer words
        that no longer stand. Changing the words of one whose edit or revision was
        accepted is refused.
        """
        if not COMMENT_ID.fullmatch(comment_id):
            raise NotAnId()
        words = _checked(body)
        if scope is CommentScope.ARTICLE and quote.strip():
            raise QuoteOfArticleNote()
        comment = self._session.get(Comment, (project.id, comment_id))
        if comment is None:
            return self._make(project, comment_id, words, quote, scope, now), True
        if comment.scope is not scope:
            raise ScopeChanged()
        if words != comment.body:
            self._reword(project, comment, words, now)
        return comment, False

    def delete(self, project: Project, comment_id: str, now: datetime) -> None:
        """Remove the comment, and the edits that answered only it, whatever became of them.

        A revision waiting that answers it is discarded.
        """
        self._remove(project, self.get(project, comment_id), now)

    def _remove(self, project: Project, comment: Comment, now: datetime) -> None:
        if comment.scope is CommentScope.ARTICLE:
            self._revisions.discard_answering(project, comment.id, now)
        alone = [
            proposal
            for proposal in self._proposals.of_comment(project, comment.id, list(ProposalStatus))
            if len(self._proposals.comments_of(proposal)) == 1
        ]
        self._session.execute(
            delete(EditProposalComment).where(
                EditProposalComment.project_id == project.id,
                EditProposalComment.comment_id == comment.id,
            )
        )
        self._session.delete(comment)
        for proposal in alone:
            self._session.delete(proposal)

    def _make(
        self,
        project: Project,
        comment_id: str,
        body: str,
        quote: str,
        scope: CommentScope,
        now: datetime,
    ) -> Comment:
        if self._count(project, Comment.detached_at.is_(None)) >= MAX_COMMENTS_PER_PROJECT:
            raise TooManyComments()
        self._forget_removed_beyond_the_limit(project, now)
        comment = Comment(
            project_id=project.id,
            id=comment_id,
            body=body,
            quote=quote.strip()[:MAX_QUOTE_CHARS],
            scope=scope,
            status=CommentStatus.PENDING,
            created_at=now,
            updated_at=now,
        )
        self._session.add(comment)
        return comment

    def _forget_removed_beyond_the_limit(self, project: Project, now: datetime) -> None:
        """Make room for one more of the ``MAX_COMMENTS_KEPT`` comments a project keeps, by
        forgetting the comments removed from the article longest ago. Rows that only grow
        would otherwise be loaded by every save."""
        excess = self._count(project, true()) - MAX_COMMENTS_KEPT + 1
        if excess <= 0:
            return
        oldest = self._session.scalars(
            select(Comment)
            .where(Comment.project_id == project.id, Comment.detached_at.is_not(None))
            .order_by(Comment.detached_at, Comment.created_at, Comment.id)
            .limit(excess)
        ).all()
        for comment in oldest:
            self._remove(project, comment, now)

    def _count(self, project: Project, condition: ColumnElement[bool]) -> int:
        held = self._session.scalar(
            select(func.count())
            .select_from(Comment)
            .where(Comment.project_id == project.id, condition)
        )
        return held or 0

    def _reword(self, project: Project, comment: Comment, body: str, now: datetime) -> None:
        if comment.status is CommentStatus.APPLIED:
            raise NoteApplied() if comment.scope is CommentScope.ARTICLE else CommentApplied()
        if comment.scope is CommentScope.ARTICLE:
            self._revisions.discard_answering(project, comment.id, now)
        for proposal in self._proposals.of_comment(project, comment.id, [ProposalStatus.PENDING]):
            self._proposals.reject(proposal, now)
        comment.body = body
        comment.status = CommentStatus.PENDING
        comment.error = None
        comment.updated_at = now


def _checked(body: str) -> str:
    """The words of a comment as stored, or the refusal that says what is wrong with them."""
    words = body.strip()
    if not words:
        raise EmptyBody()
    if len(words) > MAX_BODY_CHARS:
        raise BodyTooLong()
    return words


__all__ = ["COMMENT_ID", "CommentLedger"]
