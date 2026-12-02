"""Writing what a check found, without overwriting what the writer did meanwhile.

A check reads the article and the sources at one moment and writes minutes
later. Every result is therefore written under the article's lock and only if
what it rests on is still there: the claim's words (the ledger refuses a hash
that has changed), the links the claim had when it was read, the paragraph a
proposal was found in, and the source passage it points to. Anything else is
discarded and counted, never forced.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import AccountError
from groundscribe.checking.detection import Proposal, Ranges, covered_ranges, overlaps
from groundscribe.checking.limits import PENDING_TTL
from groundscribe.checking.snapshot import ClaimView, Snapshot
from groundscribe.checking.verdicts import Judgement, Link
from groundscribe.claims.enums import (
    ClaimKind,
    ClaimOrigin,
    ClaimState,
    EventActor,
    EventKind,
    EvidenceAttacher,
    EvidenceStance,
)
from groundscribe.claims.evidence import EvidenceLinks, Passage, locator_in_words
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger, EvidenceView, move
from groundscribe.claims.limits import MAX_EVIDENCE_PER_CLAIM
from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.document import blocks
from groundscribe.projects.models import Article
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.models import Source, SourceRevision
from groundscribe.storage.blob_store import BlobStorage

FOUND_BY_CHECK = "Found by a check as a factual statement."
NO_SOURCES_YET = "No sources yet. Add a source to check this."


@dataclass
class Tally:
    """What applying judgements did."""

    #: Assessments recorded, the proposals made included.
    checked: int = 0
    #: Claims created that are waiting for the web app to mark them.
    proposed: int = 0
    #: Results thrown away because the text or the source changed since they were read.
    discarded: int = 0
    #: Proposals dropped because the text turned out not to be a factual claim.
    dropped: int = 0

    def add(self, other: Tally) -> None:
        self.checked += other.checked
        self.proposed += other.proposed
        self.discarded += other.discarded
        self.dropped += other.dropped


def apply_judgements(
    session: Session,
    snapshot: Snapshot,
    judgements: Sequence[Judgement],
    *,
    blobs: BlobStorage,
    now: datetime,
) -> Tally:
    """Record ``judgements`` in the article, in the transaction ``session`` holds."""
    tally = Tally()
    if not judgements:
        return tally
    writer = _writer(session, snapshot, blobs, now)
    if writer is None:
        tally.discarded = len(judgements)
        return tally
    for judgement in judgements:
        if judgement.subject.claim is not None:
            writer.existing(judgement, tally)
        else:
            writer.proposed(judgement, tally)
    return tally


def apply_unjudged(
    session: Session,
    snapshot: Snapshot,
    proposals: Sequence[Proposal],
    *,
    blobs: BlobStorage,
    now: datetime,
) -> Tally:
    """Record ``proposals`` as claims nobody has judged, because there is no source text.

    Each becomes an unchecked claim waiting to be marked, with the reason "No
    sources yet", no assessment and no evidence. Under the same rules as a
    judged proposal: one whose paragraph changed meanwhile is discarded.
    """
    tally = Tally()
    if not proposals:
        return tally
    writer = _writer(session, snapshot, blobs, now)
    if writer is None:
        tally.discarded = len(proposals)
        return tally
    for proposal in proposals:
        writer.unjudged(proposal, tally)
    return tally


def _writer(
    session: Session, snapshot: Snapshot, blobs: BlobStorage, now: datetime
) -> _Writer | None:
    """The writer for the snapshot's article, locked; ``None`` if the article is gone."""
    article = session.get(Article, snapshot.article_id)
    if article is None:
        return None
    ClaimLedger(session).lock(article)
    return _Writer(session, snapshot, article, blobs, now)


class _Writer:
    def __init__(
        self,
        session: Session,
        snapshot: Snapshot,
        article: Article,
        blobs: BlobStorage,
        now: datetime,
    ) -> None:
        self._session = session
        self._snapshot = snapshot
        self._article = article
        self._blobs = blobs
        self._now = now
        self._stamp = Stamp(now, snapshot.revision_ordinal, EventActor.MODEL)
        self._ledger = ClaimLedger(session)
        self._cover: Ranges | None = None
        self._texts: dict[str, str] = {}

    def existing(self, judgement: Judgement, tally: Tally) -> None:
        view = judgement.subject.claim
        assert view is not None
        claim = self._session.get(Claim, view.id)
        if (
            claim is None
            or claim.article_id != self._article.id
            or not claim.attached
            or self._links_changed(claim, view)
        ):
            tally.discarded += 1
            return
        passage = self._passage(judgement.link)
        unlinkable = judgement.link is not None and passage is None
        if unlinkable or self._no_room_for_link(claim, passage):
            tally.discarded += 1
            return
        if not self._record(claim, view.text_hash, judgement):
            tally.discarded += 1
            return
        self._rest_links(claim, passage, judgement.link)
        tally.checked += 1

    def proposed(self, judgement: Judgement, tally: Tally) -> None:
        proposal = judgement.subject.proposal
        assert proposal is not None
        if judgement.not_factual:
            tally.dropped += 1
            return
        passage = self._passage(judgement.link)
        if not self._can_place(proposal) or (judgement.link is not None and passage is None):
            tally.discarded += 1
            return
        claim = self._create(proposal)
        # The claim was made a moment ago from these very words, so this is never refused.
        self._record(claim, claim.text_hash, judgement)
        self._rest_links(claim, passage, judgement.link)
        tally.checked += 1
        tally.proposed += 1

    def unjudged(self, proposal: Proposal, tally: Tally) -> None:
        if not self._can_place(proposal):
            tally.discarded += 1
            return
        claim = self._create(proposal)
        move(claim, ClaimState.UNCHECKED, NO_SOURCES_YET, self._now)
        tally.proposed += 1

    def _create(self, proposal: Proposal) -> Claim:
        return self._ledger.create_pending(
            self._article,
            text=proposal.quote,
            anchor=proposal.anchor,
            origin=ClaimOrigin.MODEL_CHECK,
            kind=ClaimKind.UNKNOWN,
            summary=FOUND_BY_CHECK,
            revision_ordinal=self._snapshot.revision_ordinal,
            now=self._now,
        )

    def _can_place(self, proposal: Proposal) -> bool:
        """Whether the proposal's paragraph is as it was read and nothing covers its words."""
        cover = self._current_cover()
        return self._texts.get(proposal.block_id) == proposal.block_text and not overlaps(
            cover.get(proposal.block_id, ()), proposal.start, proposal.end
        )

    def _links_changed(self, claim: Claim, view: ClaimView) -> bool:
        """Whether the claim has other links now than when it was read.

        A link the writer attached or removed meanwhile, or one that has gone
        stale, is something the model never saw, and its verdict would overwrite
        the "needs rechecking" the change left behind.
        """
        held = self._session.execute(
            select(ClaimEvidence.id, ClaimEvidence.stale).where(ClaimEvidence.claim_id == claim.id)
        )
        return frozenset((link_id, stale) for link_id, stale in held) != view.links

    def _record(self, claim: Claim, text_hash: str, judgement: Judgement) -> bool:
        return self._ledger.record_check(
            claim,
            text_hash=text_hash,
            outcome=judgement.outcome,
            reason=judgement.reason,
            kind=judgement.kind,
            revision_ordinal=self._snapshot.revision_ordinal,
            checked_by=self._snapshot.checked_by,
            summary=judgement.summary,
            now=self._now,
            checked_at=self._snapshot.taken_at,
        )

    def _current_cover(self) -> Ranges:
        """Where claims and live proposals are in the document as it is now.

        Read once, after stale proposals are removed. It also leaves the
        document's blocks in ``self._texts`` for comparing with a proposal's.
        """
        if self._cover is None:
            revisions = RevisionLog(self._session, self._blobs)
            document = revisions.document(revisions.head(self._article))
            self._texts = {block.id: block.text for block in blocks(document)}
            self._ledger.discard_stale_pending(
                self._article, created_before=self._now - PENDING_TTL, block_texts=self._texts
            )
            attached = set(
                self._session.scalars(
                    select(Claim.id).where(Claim.article_id == self._article.id, Claim.attached)
                )
            )
            pending = [
                claim.pending_anchor
                for claim in self._ledger.pending(self._article)
                if claim.pending_anchor is not None
            ]
            self._cover = covered_ranges(document, attached, pending)
        return self._cover

    def _passage(self, link: Link | None) -> Passage | None:
        """The passage ``link`` points at, if it is still in the source's current revision."""
        if link is None:
            return None
        source = self._session.get(Source, link.segment.source_id)
        revision = self._session.scalars(
            select(SourceRevision).where(
                SourceRevision.source_id == link.segment.source_id,
                SourceRevision.ordinal == link.segment.revision_ordinal,
            )
        ).one_or_none()
        if source is None or revision is None:
            return None
        try:
            return EvidenceLinks(self._session).passage(source, revision, link.segment.ordinal)
        except AccountError:
            return None

    def _no_room_for_link(self, claim: Claim, passage: Passage | None) -> bool:
        """Whether the writer's own links leave no room for the link a result rests on.

        A passage the claim is already linked to needs no room: the verdict is
        about a link it has.
        """
        if passage is None:
            return False
        held = list(
            self._session.scalars(select(ClaimEvidence).where(ClaimEvidence.claim_id == claim.id))
        )
        if any(_is_at(link, passage) for link in held):
            return False
        return (
            sum(link.attached_by is EvidenceAttacher.AUTHOR for link in held)
            >= MAX_EVIDENCE_PER_CLAIM
        )

    def _rest_links(self, claim: Claim, passage: Passage | None, link: Link | None) -> None:
        """Leave the claim's links as the verdict has them.

        The writer's own links are never removed. One the verdict rests on takes
        the verdict's stance and quote; one an earlier check rested on and this
        one does not goes back to being a citation. Of the model's own links only
        the one the verdict rests on is kept, and a link to the same passage with
        the same stance is left alone, so rechecking an unchanged claim does not
        fill its history with removals.
        """
        history = History(self._session, claim.article_id)
        resting_on_a_link = False
        for view in self._ledger.evidence(ClaimEvidence.claim_id == claim.id).get(claim.id, []):
            evidence = view.evidence
            held = passage is not None and link is not None and _is_at(evidence, passage)
            if evidence.attached_by is EvidenceAttacher.AUTHOR:
                if held and link is not None:
                    self._rest_on(claim, view, link, history)
                    resting_on_a_link = True
                elif evidence.stance is not EvidenceStance.CITED:
                    self._release(claim, view, history)
            elif held and link is not None and evidence.stance is link.stance:
                evidence.quote = link.quote
                resting_on_a_link = True
            else:
                self._session.delete(evidence)
                locator = None if view.segment is None else view.segment.locator
                history.add(
                    claim,
                    EventKind.EVIDENCE_REMOVED,
                    f"A check removed the link to {view.source_name}, {locator_in_words(locator)}.",
                    self._stamp,
                )
        if link is not None and passage is not None and not resting_on_a_link:
            EvidenceLinks(self._session).link(
                claim,
                passage,
                quote=link.quote,
                note=None,
                stance=link.stance,
                attached_by=EvidenceAttacher.MODEL,
                stamp=self._stamp,
            )

    def _rest_on(self, claim: Claim, view: EvidenceView, link: Link, history: History) -> None:
        """Show on the writer's link what the check found of it."""
        evidence = view.evidence
        if (evidence.stance, evidence.quote) == (link.stance, link.quote):
            return
        if evidence.stance is EvidenceStance.CITED:
            evidence.author_quote = evidence.quote
        evidence.stance = link.stance
        evidence.quote = link.quote
        reading = "supporting" if link.stance is EvidenceStance.SUPPORTS else "disagreeing with"
        history.add(
            claim,
            EventKind.CHECKED,
            f"A check read your link to {_where(view)} as {reading} the sentence.",
            self._stamp,
        )

    def _release(self, claim: Claim, view: EvidenceView, history: History) -> None:
        """Give the writer's link back the stance and quote it had before a check rested on it."""
        evidence = view.evidence
        evidence.stance = EvidenceStance.CITED
        evidence.quote = evidence.author_quote
        evidence.author_quote = None
        history.add(
            claim,
            EventKind.CHECKED,
            f"A check no longer rests on your link to {_where(view)}, so it is a citation again.",
            self._stamp,
        )


def _is_at(link: ClaimEvidence, passage: Passage) -> bool:
    """Whether ``link`` points at ``passage``, a passage of a source's current revision."""
    return (link.source_id, link.source_revision_ordinal, link.segment_ordinal) == (
        passage.source.id,
        passage.revision.ordinal,
        None if passage.segment is None else passage.segment.ordinal,
    )


def _where(view: EvidenceView) -> str:
    locator = None if view.segment is None else view.segment.locator
    return f"{view.source_name}, {locator_in_words(locator)}"


__all__ = [
    "FOUND_BY_CHECK",
    "NO_SOURCES_YET",
    "Tally",
    "apply_judgements",
    "apply_unjudged",
]
