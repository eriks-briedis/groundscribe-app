"""Claims reacting to their sources changing.

A link points at a passage by the hash of its text. When a source is replaced,
a passage that is still there unchanged keeps its link, even if it moved; one
that is not makes the link stale, and a claim that rested on it is no longer
known to be supported. Nothing here reads a source or asks a model: it only
compares hashes the reading already stored, and the claim waits for a check.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.claims.enums import ClaimState, EventActor, EventKind
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger, clear_resolution, move
from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.projects.models import Project
from groundscribe.sources.models import Source, SourceRevision, SourceSegment

PASSAGE_CHANGED = "The source passage changed after this was last checked."
SOURCE_UNAVAILABLE = "The linked source is no longer available."

#: States that rested on the passage, or on the writer's reading of it.
_RESTING_ON_EVIDENCE = frozenset(
    {ClaimState.EVIDENCE_LINKED, ClaimState.CONTRADICTED, ClaimState.RESOLVED}
)


class EvidenceWatcher:
    """Marks links stale, and claims for rechecking, when sources change."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def revision_read(self, session: Session, revision: SourceRevision) -> None:
        """Follow each link to its passage in ``revision``, or mark it stale.

        A revision with no text has no passage, so every link goes stale. Only
        for the source's current revision, and only for links to earlier ones:
        a revision read again after a failure replaces nothing.
        """
        source = session.get_one(Source, revision.source_id)
        if source.current_revision_id != revision.id:
            return
        project = _lock(session, source)
        links = _links(session, source, ClaimEvidence.source_revision_ordinal < revision.ordinal)
        if not links:
            return
        ordinals = _ordinals_by_hash(session, revision)
        gone = []
        for link in links:
            ordinal = _ordinal_in(ordinals, link)
            if ordinal is None:
                link.stale = True
                gone.append(link)
            else:
                link.source_revision_ordinal = revision.ordinal
                link.segment_ordinal = ordinal
        self._unsettle(
            session,
            project,
            gone,
            PASSAGE_CHANGED,
            f"{source.name} was replaced and the linked passage changed.",
        )

    def removed(self, session: Session, source: Source) -> None:
        """Drop the links to ``source``, which is being deleted."""
        project = _lock(session, source)
        self._unsettle(
            session,
            project,
            _links(session, source),
            SOURCE_UNAVAILABLE,
            f"{source.name} was deleted, so the linked passage is gone.",
        )
        session.execute(delete(ClaimEvidence).where(ClaimEvidence.source_id == source.id))

    def became_draft(self, session: Session, source: Source) -> None:
        """Keep the links to ``source``, which no longer counts as evidence, as stale ones."""
        project = _lock(session, source)
        links = _links(session, source)
        for link in links:
            link.stale = True
        self._unsettle(
            session,
            project,
            links,
            SOURCE_UNAVAILABLE,
            f"{source.name} is now a draft, so it no longer counts as evidence.",
        )

    def _unsettle(
        self,
        session: Session,
        project: Project,
        links: Sequence[ClaimEvidence],
        reason: str,
        summary: str,
    ) -> None:
        """Ask for a recheck of every claim that rested on one of ``links``."""
        claim_ids = {link.claim_id for link in links}
        if not claim_ids:
            return
        now = self._clock()
        stamp = Stamp(now, ClaimLedger(session).head_ordinal(project), EventActor.SYSTEM)
        history = History(session, project.id)
        for claim in session.scalars(select(Claim).where(Claim.id.in_(claim_ids))):
            if claim.state not in _RESTING_ON_EVIDENCE:
                continue
            reopened = claim.state is ClaimState.RESOLVED
            move(claim, ClaimState.NEEDS_RECHECKING, reason, now)
            history.add(claim, EventKind.SOURCE_CHANGED, summary, stamp)
            if reopened:
                clear_resolution(claim)
                history.add(
                    claim,
                    EventKind.REOPENED,
                    "The linked source changed, so the finding is open again.",
                    stamp,
                )


def _lock(session: Session, source: Source) -> Project:
    """The source's project, locked as a save locks it, so the two do not interleave."""
    project = session.get_one(Project, source.project_id)
    session.refresh(project, with_for_update=True)
    return project


def _links(
    session: Session, source: Source, *conditions: ColumnElement[bool]
) -> list[ClaimEvidence]:
    """The links to ``source`` that are not stale yet."""
    return list(
        session.scalars(
            select(ClaimEvidence).where(
                ClaimEvidence.source_id == source.id, ~ClaimEvidence.stale, *conditions
            )
        )
    )


def _ordinals_by_hash(session: Session, revision: SourceRevision) -> dict[str, list[int]]:
    found: dict[str, list[int]] = {}
    rows = session.execute(
        select(SourceSegment.text_hash, SourceSegment.ordinal)
        .where(SourceSegment.revision_id == revision.id)
        .order_by(SourceSegment.ordinal)
    )
    for text_hash, ordinal in rows:
        found.setdefault(text_hash, []).append(ordinal)
    return found


def _ordinal_in(ordinals: dict[str, list[int]], link: ClaimEvidence) -> int | None:
    """Where the link's passage is in the new revision, if it is there unchanged.

    A passage that has not moved stays where it was; a whole file has no hash
    to be found by.
    """
    if link.segment_text_hash is None:
        return None
    found = ordinals.get(link.segment_text_hash)
    if found is None:
        return None
    return link.segment_ordinal if link.segment_ordinal in found else found[0]


__all__ = ["PASSAGE_CHANGED", "SOURCE_UNAVAILABLE", "EvidenceWatcher"]
