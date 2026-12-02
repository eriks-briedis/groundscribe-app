"""Reading proposals, and what deciding one does to the comments it answers.

Bound to a session; never commits. A proposal answers one comment or several
(the comments of a group). The status of a comment follows its in-scope
proposals only: a suggestion about text elsewhere never changes a comment, so
the comment can be accepted or rejected without it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.errors import NoSuchProposal
from groundscribe.comments.models import Comment, EditProposal, EditProposalComment
from groundscribe.projects.models import Article

#: The sentence on a comment whose proposal could not be placed.
STALE_ERROR = (
    "The text changed while this edit was being written. Fix it again on the current text."
)

#: The statuses a proposal is shown in. A rejected one is history.
SHOWN = (ProposalStatus.PENDING, ProposalStatus.ACCEPTED, ProposalStatus.STALE)

_LIVE = (ProposalStatus.PENDING, ProposalStatus.ACCEPTED)


@dataclass(frozen=True)
class ShownProposal:
    """A proposal with the ids of the comments it answers, in the order they were made."""

    proposal: EditProposal
    comment_ids: tuple[str, ...]


class ProposalLedger:
    """The edit proposals of an article."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, article: Article, proposal_id: str) -> EditProposal:
        proposal = self._session.get(EditProposal, proposal_id)
        if proposal is None or proposal.article_id != article.id:
            raise NoSuchProposal()
        return proposal

    def shown(self, article: Article) -> list[ShownProposal]:
        """The proposals to show: pending, accepted or out of date, whose comments are all still
        in the article. Oldest first."""
        proposals = self._session.scalars(
            select(EditProposal)
            .where(EditProposal.article_id == article.id, EditProposal.status.in_(SHOWN))
            .order_by(EditProposal.created_at, EditProposal.id)
        )
        rows = self._session.execute(
            select(EditProposalComment.proposal_id, Comment.id, Comment.detached_at)
            .join(
                Comment,
                and_(
                    Comment.article_id == EditProposalComment.article_id,
                    Comment.id == EditProposalComment.comment_id,
                ),
            )
            .where(EditProposalComment.article_id == article.id)
            .order_by(Comment.created_at, Comment.id)
        )
        answered: dict[str, list[str]] = {}
        detached: set[str] = set()
        for proposal_id, comment_id, detached_at in rows:
            answered.setdefault(proposal_id, []).append(comment_id)
            if detached_at is not None:
                detached.add(proposal_id)
        return [
            ShownProposal(proposal, tuple(answered[proposal.id]))
            for proposal in proposals
            if proposal.id in answered and proposal.id not in detached
        ]

    def of_comment(
        self, article: Article, comment_id: str, statuses: Iterable[ProposalStatus]
    ) -> list[EditProposal]:
        """The proposals in one of ``statuses`` that answer the comment, oldest first."""
        return list(
            self._session.scalars(
                select(EditProposal)
                .join(EditProposalComment, EditProposalComment.proposal_id == EditProposal.id)
                .where(
                    EditProposalComment.article_id == article.id,
                    EditProposalComment.comment_id == comment_id,
                    EditProposal.status.in_(list(statuses)),
                )
                .order_by(EditProposal.created_at, EditProposal.id)
            )
        )

    def comments_of(self, proposal: EditProposal) -> list[Comment]:
        """The comments the proposal answers that still exist."""
        return list(
            self._session.scalars(
                select(Comment)
                .join(
                    EditProposalComment,
                    and_(
                        Comment.article_id == EditProposalComment.article_id,
                        Comment.id == EditProposalComment.comment_id,
                    ),
                )
                .where(EditProposalComment.proposal_id == proposal.id)
                .order_by(Comment.created_at, Comment.id)
            )
        )

    def accept(self, proposal: EditProposal, now: datetime) -> None:
        """The writer's app applied the proposal: its comments are applied."""
        self._decide(proposal, ProposalStatus.ACCEPTED, now)
        for comment in self._in_scope_comments(proposal):
            self._move(comment, CommentStatus.APPLIED, None, now)

    def undo(self, proposal: EditProposal, now: datetime) -> None:
        """An accepted proposal is taken back: it waits again, and so do its comments."""
        proposal.status = ProposalStatus.PENDING
        proposal.decided_at = None
        for comment in self._in_scope_comments(proposal):
            self._move(comment, CommentStatus.PROPOSED, None, now)

    def reject(self, proposal: EditProposal, now: datetime) -> None:
        """The proposal is dropped. Its comments wait for a new one, unless another still
        answers them."""
        self._decide(proposal, ProposalStatus.REJECTED, now)
        for comment in self._in_scope_comments(proposal):
            if not self._answered(comment, besides=proposal):
                self._move(comment, CommentStatus.PENDING, comment.error, now)

    def mark_stale(self, proposal: EditProposal, now: datetime) -> None:
        """The text changed, so the proposal cannot be placed: its comments wait, and say why."""
        self._decide(proposal, ProposalStatus.STALE, now)
        for comment in self._in_scope_comments(proposal):
            self._move(comment, CommentStatus.PENDING, STALE_ERROR, now)

    def _in_scope_comments(self, proposal: EditProposal) -> list[Comment]:
        return self.comments_of(proposal) if proposal.in_scope else []

    def _answered(self, comment: Comment, *, besides: EditProposal) -> bool:
        """Whether a proposal other than ``besides`` that is waiting or accepted answers the
        comment's passage."""
        found = self._session.scalars(
            select(EditProposal.id)
            .join(EditProposalComment, EditProposalComment.proposal_id == EditProposal.id)
            .where(
                EditProposalComment.article_id == comment.article_id,
                EditProposalComment.comment_id == comment.id,
                EditProposal.in_scope.is_(True),
                EditProposal.status.in_(_LIVE),
                EditProposal.id != besides.id,
            )
            .limit(1)
        )
        return found.first() is not None

    @staticmethod
    def _decide(proposal: EditProposal, status: ProposalStatus, now: datetime) -> None:
        proposal.status = status
        proposal.decided_at = now

    @staticmethod
    def _move(comment: Comment, status: CommentStatus, error: str | None, now: datetime) -> None:
        comment.status = status
        comment.error = error
        comment.updated_at = now


__all__ = ["SHOWN", "STALE_ERROR", "ProposalLedger", "ShownProposal"]
