"""Storing what a run found, without overwriting what the writer did meanwhile.

A run reads the article and the comments at one moment and writes minutes
later. Every group is therefore written under the project's lock and only if
what it rests on is still there: the comments as they were read (waiting, with
the same words, their mark in the article), and the text at its place. A group
whose comments changed is not recorded. A proposal for text that changed is
recorded as out of date, never forced, and a suggestion for text that changed is
dropped.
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
    BlocksTarget,
    Comment,
    EditProposal,
    EditProposalComment,
    RangeTarget,
    Target,
)
from groundscribe.comments.proposals import ProposalLedger
from groundscribe.document import blocks
from groundscribe.document.utf16 import utf16_length, utf16_slice
from groundscribe.editing.errors import NO_CHANGE
from groundscribe.editing.material import Material
from groundscribe.editing.scopes import Group
from groundscribe.editing.snapshot import CommentView, Snapshot
from groundscribe.editing.verify import Verified
from groundscribe.projects.models import Project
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
        project = self._locked_project()
        rows = None if project is None else self._unchanged(project, group.comments)
        if project is None or rows is None:
            return Outcome(Result.SKIPPED)
        texts = _Texts(self._session, project, self._blobs)
        for comment in rows:
            self._supersede(project, comment)
        answer = self._answer(project, rows, material, verified, target, texts)
        suggestions, dropped = self._suggestions(project, rows, verified, texts)
        made = [*([] if answer is None else [answer]), *suggestions]
        proposal_ids = tuple(proposal.id for proposal in made)
        ids = tuple(comment.id for comment in group.comments)
        if answer is None:
            return Outcome(Result.NO_CHANGE, proposal_ids, ids if made else (), dropped)
        status = Result.STALE if answer.status is ProposalStatus.STALE else Result.PROPOSED
        return Outcome(status, proposal_ids, ids, dropped)

    def _answer(
        self,
        project: Project,
        comments: list[Comment],
        material: Material,
        verified: Verified,
        target: Target,
        texts: _Texts,
    ) -> EditProposal | None:
        """The proposal for the passage, or ``None`` and the comments told that nothing changes.

        It is stored out of date when the text at its place is not the text the model read.
        """
        if verified.replacement is None:
            self._comments_become(comments, CommentStatus.PENDING, NO_CHANGE)
            return None
        proposal = self._add(
            project,
            comments,
            in_scope=True,
            target=target,
            original=material.original,
            replacement=verified.replacement,
            note=verified.note,
            figures=verified.unverified_figures,
        )
        if texts.holds(target):
            self._comments_become(comments, CommentStatus.PROPOSED, None)
        else:
            self._proposals.mark_stale(proposal, self._now)
        return proposal

    def _suggestions(
        self, project: Project, comments: list[Comment], verified: Verified, texts: _Texts
    ) -> tuple[list[EditProposal], int]:
        """The suggestions whose text is still where it was read, and how many were dropped."""
        kept = [
            self._add(
                project,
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
        project = self._locked_project()
        rows = [] if project is None else self._still(project, comments)
        self._comments_become(rows, CommentStatus.PENDING, sentence)
        return len(rows)

    def _locked_project(self) -> Project | None:
        project = self._session.get(Project, self._snapshot.project_id)
        if project is not None:
            self._comments.lock(project)
        return project

    def _unchanged(self, project: Project, views: Sequence[CommentView]) -> list[Comment] | None:
        """The comments as rows, if every one is still as the run read it; otherwise ``None``."""
        rows = self._still(project, views)
        return rows if len(rows) == len(views) else None

    def _still(self, project: Project, views: Sequence[CommentView]) -> list[Comment]:
        """The comments that are still waiting, in the article, with the same words as when the
        run read them."""
        found = (self._session.get(Comment, (project.id, view.id)) for view in views)
        return [
            row
            for row, view in zip(found, views, strict=True)
            if row is not None
            and row.status is CommentStatus.PENDING
            and row.body == view.body
            and row.detached_at is None
        ]

    def _supersede(self, project: Project, comment: Comment) -> None:
        """Reject the suggestions an earlier run left for the comment: this run answers it anew."""
        for proposal in self._proposals.of_comment(project, comment.id, [ProposalStatus.PENDING]):
            if not proposal.in_scope:
                self._proposals.reject(proposal, self._now)

    def _add(
        self,
        project: Project,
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
            project_id=project.id,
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
                proposal_id=proposal.id, comment_id=comment.id, project_id=project.id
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

    def __init__(self, session: Session, project: Project, blobs: BlobStorage) -> None:
        revisions = RevisionLog(session, blobs)
        self._blocks = blocks(revisions.document(revisions.head(project)))
        self._by_id = {block.id: block.text for block in self._blocks}

    def holds(self, target: Target) -> bool:
        """Whether the text the target quotes is still where the target says."""
        if target["kind"] == "range":
            return self._range_holds(target)
        return self._blocks_hold(target)

    def _range_holds(self, target: RangeTarget) -> bool:
        text = self._by_id.get(target["block_id"])
        if text is None or target["end"] > utf16_length(text):
            return False
        try:
            return utf16_slice(text, target["start"], target["end"]) == target["quote"]
        except ValueError:
            return False

    def _blocks_hold(self, target: BlocksTarget) -> bool:
        ids = target["block_ids"]
        order = [block.id for block in self._blocks]
        if ids[0] not in order:
            return False
        first = order.index(ids[0])
        if order[first : first + len(ids)] != ids:
            return False
        return "\n\n".join(self._by_id[block_id] for block_id in ids) == target["quote"]


__all__ = ["Outcome", "Recorder", "Result"]
