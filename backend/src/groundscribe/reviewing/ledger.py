"""The reviews of an article, the latest of them, and what the writer's decisions do to its notes.

Bound to a session; never commits. Whoever decides a note takes the article's row lock first,
as the recording of a review does, so a decision cannot interleave with the review that
replaces the notes it is about.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.comments.models import Comment
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article
from groundscribe.reviewing.enums import NoteDecision, NoteStatus
from groundscribe.reviewing.errors import (
    CommentNotAllowed,
    CommentNotNamed,
    NoSuchCommentForNote,
    NoSuchNote,
    NoteDecided,
    NoteOpen,
)
from groundscribe.reviewing.models import Review, ReviewNote


class ReviewLedger:
    """The review of an article as its owner sees it."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, article: Article) -> None:
        """Take the article's row lock, and read its row again."""
        lock_article(self._session, article)

    def latest(self, article: Article) -> Review | None:
        """The review the article keeps, if one finished."""
        return self._session.scalars(
            select(Review)
            .where(Review.article_id == article.id)
            .order_by(Review.round.desc(), Review.created_at.desc(), Review.id)
            .limit(1)
        ).first()

    def reviews(self, article: Article) -> list[Review]:
        """The reviews the article keeps, the newest first."""
        return list(
            self._session.scalars(
                select(Review)
                .where(Review.article_id == article.id)
                .order_by(Review.round.desc(), Review.created_at.desc(), Review.id)
            )
        )

    def notes(self, review: Review) -> list[ReviewNote]:
        """The notes of the review, in the order the editor gave them."""
        return list(
            self._session.scalars(
                select(ReviewNote)
                .where(ReviewNote.review_id == review.id)
                .order_by(ReviewNote.position, ReviewNote.id)
            )
        )

    def note(self, article: Article, note_id: str) -> ReviewNote:
        """A note of the latest review. The notes of the rounds before are history: they are
        told to the editor, and the writer decides about no more of them."""
        found = self._session.get(ReviewNote, note_id)
        latest = self.latest(article)
        if found is None or found.article_id != article.id or latest is None:
            raise NoSuchNote()
        if found.review_id != latest.id:
            raise NoSuchNote()
        return found

    def decide(
        self,
        article: Article,
        note: ReviewNote,
        decision: NoteDecision,
        comment_id: str | None,
        now: datetime,
    ) -> None:
        """Record what the writer decided about the note.

        Only an open note is accepted or discarded, and an accepted note names a comment of the
        article, which the writer's app made first. Only a decided note is reopened, and it
        forgets the comment. Raises the refusal that says what is wrong.
        """
        if comment_id is not None and decision is not NoteDecision.ACCEPTED:
            raise CommentNotAllowed()
        match decision:
            case NoteDecision.ACCEPTED:
                if note.status is not NoteStatus.OPEN:
                    raise NoteDecided()
                if comment_id is None:
                    raise CommentNotNamed()
                if self._session.get(Comment, (article.id, comment_id)) is None:
                    raise NoSuchCommentForNote()
                self._move(note, NoteStatus.ACCEPTED, comment_id, now)
            case NoteDecision.DISCARDED:
                if note.status is not NoteStatus.OPEN:
                    raise NoteDecided()
                self._move(note, NoteStatus.DISCARDED, None, now)
            case NoteDecision.REOPENED:
                if note.status is NoteStatus.OPEN:
                    raise NoteOpen()
                self._move(note, NoteStatus.OPEN, None, None)

    @staticmethod
    def _move(
        note: ReviewNote, status: NoteStatus, comment_id: str | None, at: datetime | None
    ) -> None:
        note.status = status
        note.comment_id = comment_id
        note.decided_at = at


__all__ = ["ReviewLedger"]
