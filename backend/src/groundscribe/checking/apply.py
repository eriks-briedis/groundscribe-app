"""Writing what a check found, without overwriting what the writer did meanwhile.

A check reads the article and the sources at one moment and writes minutes
later. Every result is therefore written under the project's lock and only if
what it rests on is still there: the claim's words (the ledger refuses a hash
that has changed), the paragraph a proposal was found in, and the source
passage it points to. Anything else is discarded and counted, never forced.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import AccountError
from groundscribe.checking.detection import Ranges, covered_ranges, overlaps
from groundscribe.checking.limits import PENDING_TTL
from groundscribe.checking.snapshot import Snapshot
from groundscribe.checking.verdicts import Judgement, Link
from groundscribe.claims.enums import (
    ClaimOrigin,
    EventActor,
    EventKind,
    EvidenceAttacher,
)
from groundscribe.claims.evidence import EvidenceLinks, Passage, locator_in_words
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.limits import MAX_EVIDENCE_PER_CLAIM
from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.document import blocks
from groundscribe.projects.models import Project
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.models import Source, SourceRevision
from groundscribe.storage.blob_store import BlobStorage

FOUND_BY_CHECK = "Found by a check as a factual statement."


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
    """Record ``judgements`` in the project, in the transaction ``session`` holds."""
    tally = Tally()
    if not judgements:
        return tally
    project = session.get(Project, snapshot.project_id)
    if project is None:
        tally.discarded = len(judgements)
        return tally
    ClaimLedger(session).lock(project)
    writer = _Writer(session, snapshot, project, blobs, now)
    for judgement in judgements:
        if judgement.subject.claim is not None:
            writer.existing(judgement, tally)
        else:
            writer.proposed(judgement, tally)
    return tally


class _Writer:
    def __init__(
        self,
        session: Session,
        snapshot: Snapshot,
        project: Project,
        blobs: BlobStorage,
        now: datetime,
    ) -> None:
        self._session = session
        self._snapshot = snapshot
        self._project = project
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
        if claim is None or claim.project_id != self._project.id or not claim.attached:
            tally.discarded += 1
            return
        passage = self._passage(judgement.link)
        unlinkable = judgement.link is not None and passage is None
        if unlinkable or self._no_room_for_link(claim, judgement):
            tally.discarded += 1
            return
        if not self._record(claim, view.text_hash, judgement):
            tally.discarded += 1
            return
        self._replace_model_links(claim, passage, judgement.link)
        tally.checked += 1

    def proposed(self, judgement: Judgement, tally: Tally) -> None:
        proposal = judgement.subject.proposal
        assert proposal is not None
        if judgement.not_factual:
            tally.dropped += 1
            return
        cover = self._current_cover()
        passage = self._passage(judgement.link)
        if (
            self._texts.get(proposal.block_id) != proposal.block_text
            or overlaps(cover.get(proposal.block_id, ()), proposal.start, proposal.end)
            or (judgement.link is not None and passage is None)
        ):
            tally.discarded += 1
            return
        claim = self._ledger.create_pending(
            self._project,
            text=proposal.quote,
            anchor=proposal.anchor,
            origin=ClaimOrigin.MODEL_CHECK,
            kind=judgement.kind,
            summary=FOUND_BY_CHECK,
            revision_ordinal=self._snapshot.revision_ordinal,
            now=self._now,
        )
        # The claim was made a moment ago from these very words, so this is never refused.
        self._record(claim, claim.text_hash, judgement)
        self._replace_model_links(claim, passage, judgement.link)
        tally.checked += 1
        tally.proposed += 1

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
        )

    def _current_cover(self) -> Ranges:
        """Where claims and live proposals are in the document as it is now.

        Read once, after stale proposals are removed. It also leaves the
        document's blocks in ``self._texts`` for comparing with a proposal's.
        """
        if self._cover is None:
            revisions = RevisionLog(self._session, self._blobs)
            document = revisions.document(revisions.head(self._project))
            self._texts = {block.id: block.text for block in blocks(document)}
            self._ledger.discard_stale_pending(
                self._project, created_before=self._now - PENDING_TTL, block_texts=self._texts
            )
            attached = set(
                self._session.scalars(
                    select(Claim.id).where(Claim.project_id == self._project.id, Claim.attached)
                )
            )
            pending = [
                claim.pending_anchor
                for claim in self._ledger.pending(self._project)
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

    def _no_room_for_link(self, claim: Claim, judgement: Judgement) -> bool:
        """Whether the writer's own links leave no room for the one this result adds."""
        if judgement.link is None:
            return False
        held = self._session.execute(
            select(func.count()).where(
                ClaimEvidence.claim_id == claim.id,
                ClaimEvidence.attached_by == EvidenceAttacher.AUTHOR,
            )
        ).scalar_one()
        return held >= MAX_EVIDENCE_PER_CLAIM

    def _replace_model_links(
        self, claim: Claim, passage: Passage | None, link: Link | None
    ) -> None:
        """Leave the claim with the model's one new link, and the writer's own untouched.

        A link to the same passage with the same stance is kept, so rechecking
        an unchanged claim does not fill its history with removals.
        """
        history = History(self._session, claim.project_id)
        kept = False
        held = self._ledger.evidence(
            ClaimEvidence.claim_id == claim.id, ClaimEvidence.attached_by == EvidenceAttacher.MODEL
        ).get(claim.id, [])
        for view in held:
            evidence = view.evidence
            if link is not None and (
                evidence.source_id,
                evidence.source_revision_ordinal,
                evidence.segment_ordinal,
                evidence.stance,
            ) == (
                link.segment.source_id,
                link.segment.revision_ordinal,
                link.segment.ordinal,
                link.stance,
            ):
                evidence.quote = link.quote
                kept = True
                continue
            locator = None if view.segment is None else view.segment.locator
            self._session.delete(evidence)
            history.add(
                claim,
                EventKind.EVIDENCE_REMOVED,
                f"A check removed the link to {view.source_name}, {locator_in_words(locator)}.",
                self._stamp,
            )
        if link is not None and passage is not None and not kept:
            EvidenceLinks(self._session).link(
                claim,
                passage,
                quote=link.quote,
                note=None,
                stance=link.stance,
                attached_by=EvidenceAttacher.MODEL,
                stamp=self._stamp,
            )


__all__ = ["FOUND_BY_CHECK", "Tally", "apply_judgements"]
