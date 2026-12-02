"""Claims reacting to their sources changing.

A link points at a passage by the hash of its text. When a source is replaced,
a passage that is still there unchanged keeps its link, even if it moved; one
that is not makes the link stale, and a claim that rested on it is no longer
known to be supported. A stale link is not lost: when a later revision holds
the passage unchanged again, or a draft becomes a source again, the link is
found again by the same hash, and a claim that went to "needs rechecking" only
because of it goes back to what the last check found. Nothing here reads a
source or asks a model: it only compares hashes the reading already stored, and
a claim that cannot be put back waits for a check.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import ColumnElement, delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.claims.enums import CheckOutcome, ClaimState, EventActor, EventKind
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger, clear_resolution, move
from groundscribe.claims.models import Claim, ClaimEvent, ClaimEvidence
from groundscribe.db import lock_row
from groundscribe.projects.models import Article, Project
from groundscribe.sources.enums import SourceRole
from groundscribe.sources.models import Source, SourceRevision, SourceSegment

PASSAGE_CHANGED = "The source passage changed after this was last checked."
SOURCE_UNAVAILABLE = "The linked source is no longer available."

#: States that rested on the passage, or on the writer's reading of it.
_RESTING_ON_EVIDENCE = frozenset(
    {ClaimState.EVIDENCE_LINKED, ClaimState.CONTRADICTED, ClaimState.RESOLVED}
)

#: What a check can have found for a claim whose state a source change took away.
_RESTORABLE = frozenset({CheckOutcome.EVIDENCE_LINKED, CheckOutcome.CONTRADICTED})


class EvidenceWatcher:
    """Marks links stale, and claims for rechecking, when sources change."""

    def __init__(self, clock: Clock) -> None:
        self._clock = clock

    def revision_read(self, session: Session, revision: SourceRevision) -> None:
        """Follow each link to its passage in ``revision``, or mark it stale.

        A revision with no text has no passage, so every link goes stale. A link
        that is stale already, and whose passage is in ``revision`` unchanged, is
        live again. Only for the source's current revision, and only for live
        links to earlier ones: a revision read again after a failure replaces
        nothing.
        """
        source = session.get_one(Source, revision.source_id)
        if source.current_revision_id != revision.id:
            return
        _lock(session, source)
        links = _links(session, source, ClaimEvidence.source_revision_ordinal < revision.ordinal)
        # A draft is not evidence: its links stay stale whatever it holds.
        stale = _stale_links(session, source) if source.role is SourceRole.SOURCE else []
        if not links and not stale:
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
            gone,
            PASSAGE_CHANGED,
            f"{source.name} was replaced and the linked passage changed.",
        )
        self._settle(
            session,
            _revive(stale, ordinals, revision),
            f"{source.name} was replaced and the linked passage is there again.",
        )

    def removed(self, session: Session, source: Source) -> None:
        """Drop the links to ``source``, which is being deleted."""
        _lock(session, source)
        self._unsettle(
            session,
            _links(session, source),
            SOURCE_UNAVAILABLE,
            f"{source.name} was deleted, so the linked passage is gone.",
        )
        session.execute(delete(ClaimEvidence).where(ClaimEvidence.source_id == source.id))

    def became_draft(self, session: Session, source: Source) -> None:
        """Keep the links to ``source``, which no longer counts as evidence, as stale ones.

        A claim the writer resolved stays resolved: nothing about the passage
        changed, and the writer's decision does not rest on where the source is
        used, so it is there to come back to if the source becomes evidence again.
        """
        _lock(session, source)
        links = _links(session, source)
        for link in links:
            link.stale = True
        self._unsettle(
            session,
            links,
            SOURCE_UNAVAILABLE,
            f"{source.name} is now a draft, so it no longer counts as evidence.",
            keep_resolutions=True,
        )

    def became_source(self, session: Session, source: Source) -> None:
        """Find the links to ``source``, evidence again, in its current revision."""
        _lock(session, source)
        stale = _stale_links(session, source)
        if not stale:
            return
        revision = session.get_one(SourceRevision, source.current_revision_id)
        self._settle(
            session,
            _revive(stale, _ordinals_by_hash(session, revision), revision),
            f"{source.name} is a source again, so the linked passage counts as evidence.",
        )

    def _unsettle(
        self,
        session: Session,
        links: Sequence[ClaimEvidence],
        reason: str,
        summary: str,
        *,
        keep_resolutions: bool = False,
    ) -> None:
        """Ask for a recheck of every claim that rested on one of ``links``.

        A resolved claim is reopened too, unless ``keep_resolutions`` says its
        resolution outlasts this change; it then only has the change in its history.
        """
        claim_ids = {link.claim_id for link in links}
        if not claim_ids:
            return
        now = self._clock()
        events = _Events(session, now)
        for claim in session.scalars(select(Claim).where(Claim.id.in_(claim_ids))):
            if claim.state not in _RESTING_ON_EVIDENCE:
                continue
            history, stamp = events.history(claim), events.stamp(claim)
            reopened = claim.state is ClaimState.RESOLVED
            if reopened and keep_resolutions:
                history.add(claim, EventKind.SOURCE_CHANGED, summary, stamp)
                continue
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

    def _settle(
        self,
        session: Session,
        revived: Sequence[ClaimEvidence],
        summary: str,
    ) -> None:
        """Put back the state of each claim a source change took it out of, now its links are live.

        Only a claim that is waiting for a check for no other reason than this
        (the change is the last thing that happened to it), whose every link is
        live and whose words are those the last check read. It gets back what
        that check found. Any other claim keeps waiting: the next check clears it.
        """
        claim_ids = {link.claim_id for link in revived}
        if not claim_ids:
            return
        session.flush()
        now = self._clock()
        events = _Events(session, now)
        for claim in session.scalars(select(Claim).where(Claim.id.in_(claim_ids))):
            found = claim.checked_state
            if (
                claim.state is not ClaimState.NEEDS_RECHECKING
                or claim.reason not in (PASSAGE_CHANGED, SOURCE_UNAVAILABLE)
                or found not in _RESTORABLE
                or claim.checked_text_hash != claim.text_hash
                or _has_stale_links(session, claim)
                or _last_event(session, claim) is not EventKind.SOURCE_CHANGED
            ):
                continue
            assert found is not None
            move(claim, found.state, claim.checked_reason, now)
            events.history(claim).add(claim, EventKind.SOURCE_CHANGED, summary, events.stamp(claim))


def _lock(session: Session, source: Source) -> None:
    """The project's articles, locked as a save locks one, so the two do not interleave.

    Every article of the project, not those found to rest on the source: a link that is being
    added to another one, in a transaction that has not committed, is not seen yet, and its
    claim is rewritten here once it is. The project's row first and then the articles' in the
    order of their ids, as everyone who writes an article does (see ``projects.locks``).
    """
    lock_row(session, session.get_one(Project, source.project_id))
    for article in session.scalars(
        select(Article).where(Article.project_id == source.project_id).order_by(Article.id)
    ):
        lock_row(session, article)


class _Events:
    """What writes the history of the claims a source change reaches: one history and one stamp
    for each article, made when the first of its claims needs them."""

    def __init__(self, session: Session, now: datetime) -> None:
        self._session = session
        self._now = now
        self._histories: dict[str, History] = {}
        self._stamps: dict[str, Stamp] = {}

    def history(self, claim: Claim) -> History:
        found = self._histories.get(claim.article_id)
        if found is None:
            found = self._histories[claim.article_id] = History(self._session, claim.article_id)
        return found

    def stamp(self, claim: Claim) -> Stamp:
        found = self._stamps.get(claim.article_id)
        if found is None:
            article = self._session.get_one(Article, claim.article_id)
            head = ClaimLedger(self._session).head_ordinal(article)
            found = self._stamps[claim.article_id] = Stamp(self._now, head, EventActor.SYSTEM)
        return found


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


def _stale_links(session: Session, source: Source) -> list[ClaimEvidence]:
    """The links to ``source`` that are stale."""
    return list(
        session.scalars(
            select(ClaimEvidence).where(
                ClaimEvidence.source_id == source.id, ClaimEvidence.stale.is_(True)
            )
        )
    )


def _revive(
    stale: Sequence[ClaimEvidence], ordinals: dict[str, list[int]], revision: SourceRevision
) -> list[ClaimEvidence]:
    """Make live again the stale links whose passage is in ``revision`` unchanged; those links."""
    revived = []
    for link in stale:
        ordinal = _ordinal_in(ordinals, link)
        if ordinal is not None:
            link.stale = False
            link.source_revision_ordinal = revision.ordinal
            link.segment_ordinal = ordinal
            revived.append(link)
    return revived


def _has_stale_links(session: Session, claim: Claim) -> bool:
    return (
        session.scalars(
            select(ClaimEvidence.id)
            .where(ClaimEvidence.claim_id == claim.id, ClaimEvidence.stale.is_(True))
            .limit(1)
        ).first()
        is not None
    )


def _last_event(session: Session, claim: Claim) -> EventKind | None:
    """What most recently happened to the claim."""
    return session.scalars(
        select(ClaimEvent.kind)
        .where(ClaimEvent.claim_id == claim.id)
        .order_by(ClaimEvent.sequence.desc())
        .limit(1)
    ).first()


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
