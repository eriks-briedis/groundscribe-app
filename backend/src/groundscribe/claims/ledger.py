"""Reading the claim records, and the operations a checking step writes to them with.

Bound to a session; never commits. A check by a model (see
:mod:`groundscribe.checking`) records its results through
:meth:`ClaimLedger.create_pending` and :meth:`ClaimLedger.record_check`, which
keep the rule that a result for words that have since changed is never recorded.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from groundscribe.claims.enums import (
    CheckOutcome,
    ClaimKind,
    ClaimOrigin,
    ClaimState,
    EventActor,
    EventKind,
)
from groundscribe.claims.errors import NoSuchClaim
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.models import Claim, ClaimEvidence, PendingAnchor
from groundscribe.db import lock_row
from groundscribe.document.text import new_block_id
from groundscribe.projects.models import Project, Revision
from groundscribe.sources.enums import LocatorKind
from groundscribe.sources.models import Source, SourceRevision, SourceSegment

#: The shape of a claim id: that of a block id.
CLAIM_ID = re.compile(r"[a-z0-9]{10}")


def new_claim_id() -> str:
    """A fresh id for a claim that is not marked in a document yet."""
    return new_block_id()


def move(claim: Claim, state: ClaimState, reason: str | None, now: datetime) -> None:
    """Give the claim a state and the sentence that says why."""
    claim.state = state
    claim.reason = reason
    claim.updated_at = now


def clear_resolution(claim: Claim) -> None:
    claim.resolved_reason = None
    claim.resolved_note = None
    claim.resolved_at = None
    claim.resolved_text_hash = None


@dataclass(frozen=True)
class EvidenceView:
    """A link with what is needed to show it: the source, its locator kind, the passage."""

    evidence: ClaimEvidence
    source_name: str
    locator_kind: LocatorKind
    #: ``None`` for a link to a whole file.
    segment: SourceSegment | None


class ClaimLedger:
    """Claims as the owner of their project sees them."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def lock(self, project: Project) -> None:
        """Take the project's row lock, and read its row again.

        A save reconciles claims under this lock; whoever else changes a claim
        takes it first, so the two run one after the other. SQLite needs no
        row lock: a writing transaction there already holds the database's.
        """
        lock_row(self._session, project)

    @staticmethod
    def is_pending(claim: Claim) -> bool:
        """A proposal: found by a check, and not marked in the article yet."""
        return not claim.attached and claim.pending_anchor is not None

    def head_ordinal(self, project: Project) -> int:
        """The number of the project's current revision: what an event is stamped with."""
        return self._session.execute(
            select(Revision.ordinal).where(Revision.id == project.head_revision_id)
        ).scalar_one()

    def get(self, project: Project, claim_id: str) -> Claim:
        claim = self._session.get(Claim, claim_id)
        if claim is None or claim.project_id != project.id:
            raise NoSuchClaim()
        return claim

    def listing(self, project: Project) -> list[Claim]:
        """Every claim of the project, attached or not, oldest first."""
        return list(
            self._session.scalars(
                select(Claim)
                .where(Claim.project_id == project.id)
                .order_by(Claim.created_at, Claim.id)
            )
        )

    def pending(self, project: Project) -> list[Claim]:
        """The project's proposals that are not marked in the article yet, oldest first."""
        return [claim for claim in self.listing(project) if self.is_pending(claim)]

    def discard(self, claim: Claim) -> None:
        """Delete a claim with its links and history. For a proposal nobody placed."""
        self._session.delete(claim)

    def discard_stale_pending(
        self, project: Project, *, created_before: datetime, block_texts: Mapping[str, str]
    ) -> int:
        """Delete proposals that were never placed and can no longer be.

        A proposal is stale when it was made before ``created_before``, or when
        the block it names no longer holds its quote. ``block_texts`` is the
        plain text of each block of the current document, by block id. Returns
        how many were deleted.
        """
        stale = [
            claim
            for claim in self.pending(project)
            if claim.created_at < created_before
            or claim.pending_anchor is None
            or claim.pending_anchor["quote"]
            not in block_texts.get(claim.pending_anchor["block_id"], "")
        ]
        for claim in stale:
            self.discard(claim)
        return len(stale)

    def evidence(self, *conditions: ColumnElement[bool]) -> dict[str, list[EvidenceView]]:
        """The links of the claims chosen by ``conditions``, by claim id, in one query."""
        rows = self._session.execute(
            select(ClaimEvidence, Source.name, SourceRevision.locator_kind, SourceSegment)
            .join(Claim, Claim.id == ClaimEvidence.claim_id)
            .join(Source, Source.id == ClaimEvidence.source_id)
            .join(
                SourceRevision,
                and_(
                    SourceRevision.source_id == ClaimEvidence.source_id,
                    SourceRevision.ordinal == ClaimEvidence.source_revision_ordinal,
                ),
            )
            .outerjoin(
                SourceSegment,
                and_(
                    SourceSegment.revision_id == SourceRevision.id,
                    SourceSegment.ordinal == ClaimEvidence.segment_ordinal,
                ),
            )
            .where(*conditions)
            .order_by(ClaimEvidence.created_at, ClaimEvidence.id)
        )
        found: dict[str, list[EvidenceView]] = {}
        for evidence, name, locator_kind, segment in rows:
            found.setdefault(evidence.claim_id, []).append(
                EvidenceView(evidence, name, locator_kind, segment)
            )
        return found

    def findings(self, *conditions: ColumnElement[bool]) -> dict[str, dict[ClaimState, int]]:
        """How many attached claims are in each state, by project, for the projects chosen."""
        rows = self._session.execute(
            select(Claim.project_id, Claim.state, func.count())
            .where(Claim.attached, *conditions)
            .group_by(Claim.project_id, Claim.state)
        )
        found: dict[str, dict[ClaimState, int]] = {}
        for project_id, state, count in rows:
            found.setdefault(project_id, {})[state] = count
        return found

    def create_pending(
        self,
        project: Project,
        *,
        text: str,
        anchor: PendingAnchor,
        origin: ClaimOrigin,
        kind: ClaimKind,
        summary: str,
        revision_ordinal: int,
        now: datetime,
    ) -> Claim:
        """A claim that is not marked in the document yet, with where it should be.

        It is ``unchecked``, not attached, and keeps its ``anchor`` until a
        save finds its mark in the document. ``summary`` is the first line of
        its history.
        """
        claim = Claim(
            id=new_claim_id(),
            project_id=project.id,
            text=text,
            text_hash=claim_hash(text),
            state=ClaimState.UNCHECKED,
            kind=kind,
            origin=origin,
            attached=False,
            pending_anchor=anchor,
            created_at=now,
            updated_at=now,
        )
        self._session.add(claim)
        History(self._session, project.id).created(
            claim, summary, Stamp(now, revision_ordinal, EventActor.MODEL)
        )
        return claim

    def record_check(
        self,
        claim: Claim,
        *,
        text_hash: str,
        outcome: CheckOutcome,
        reason: str,
        kind: ClaimKind,
        revision_ordinal: int,
        checked_by: str,
        summary: str,
        now: datetime,
        checked_at: datetime | None = None,
    ) -> bool:
        """Record what a check found out about the words whose hash is ``text_hash``.

        Nothing is recorded, and ``False`` is returned, when the claim's words
        have changed since: a result for older text never overwrites newer
        text. A resolved claim stays resolved; the assessment is kept beside it.

        The assessment dates from ``checked_at``, when what it read was read,
        and from ``now`` if no other moment is given: a source read after that
        moment is one this assessment did not see.
        """
        if claim.text_hash != text_hash:
            return False
        claim.kind = kind
        claim.checked_at = checked_at or now
        claim.checked_revision_ordinal = revision_ordinal
        claim.checked_text_hash = text_hash
        claim.checked_by = checked_by
        claim.checked_state = outcome
        claim.checked_reason = reason
        if claim.state is not ClaimState.RESOLVED:
            move(claim, outcome.state, reason, now)
        History(self._session, claim.project_id).add(
            claim, EventKind.CHECKED, summary, Stamp(now, revision_ordinal, EventActor.MODEL)
        )
        return True


__all__ = [
    "CLAIM_ID",
    "ClaimLedger",
    "EvidenceView",
    "clear_resolution",
    "move",
    "new_claim_id",
]
