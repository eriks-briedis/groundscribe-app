"""Linking a claim to the passage of a source that bears on it, and removing the link.

A link is a pointer, not a verdict. The writer's own links are ``cited``: they
say where to look, and the claim then waits for a check. Nothing here decides
whether a passage supports a sentence.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import InvalidInput, NotFound
from groundscribe.claims.enums import (
    ClaimState,
    EventKind,
    EvidenceAttacher,
    EvidenceStance,
)
from groundscribe.claims.errors import (
    EvidenceLimitReached,
    NoSuchEvidence,
    NotEvidence,
    RevisionReplaced,
)
from groundscribe.claims.hashing import normalise
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import ClaimLedger, move
from groundscribe.claims.limits import MAX_EVIDENCE_PER_CLAIM, MAX_FILE_NOTE_LENGTH
from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.errors import NotReady
from groundscribe.sources.models import Source, SourceRevision, SourceSegment

NOT_CHECKED_YET = "Evidence was attached. It has not been checked against the sentence yet."
LINKED_BY_HAND = "Linked by hand to a file that cannot be read as text, so it could not be checked."
LINK_REMOVED = "A linked passage was removed."


@dataclass(frozen=True)
class Passage:
    """What a link points at: a segment of a revision, or the whole file (no ``segment``)."""

    source: Source
    revision: SourceRevision
    segment: SourceSegment | None


def locator_in_words(locator: dict[str, Any] | None) -> str:
    """Where a passage is, as a sentence would say it."""
    if locator is None:
        return "the whole file"
    if "line_start" in locator:
        first, last = locator["line_start"], locator["line_end"]
        return f"line {first}" if first == last else f"lines {first} to {last}"
    if "page" in locator:
        page = f"page {locator['page']}"
        return (
            page
            if locator.get("paragraph") is None
            else f"{page}, paragraph {locator['paragraph']}"
        )
    if "row" in locator:
        return "the header row" if locator["row"] == 0 else f"row {locator['row']}"
    return f"paragraph {locator['paragraph']}"


class EvidenceLinks:
    """The links of an article's claims. Bound to a session; never commits."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def passage(
        self, source: Source, revision: SourceRevision, segment_ordinal: int | None
    ) -> Passage:
        """The passage a link may point at, or the refusal that says why it may not.

        Only the source's current revision can be linked: a link to a replaced
        one would be stale at birth.
        """
        if source.role is not SourceRole.SOURCE:
            raise NotEvidence()
        if revision.id != source.current_revision_id:
            raise RevisionReplaced()
        if segment_ordinal is None:
            return Passage(source, revision, None)
        if revision.status is not RevisionStatus.READY:
            raise NotReady("This file has not been read, so a passage of it cannot be linked.")
        segment = self._session.scalars(
            select(SourceSegment).where(
                SourceSegment.revision_id == revision.id, SourceSegment.ordinal == segment_ordinal
            )
        ).one_or_none()
        if segment is None:
            raise NotFound("No such passage.")
        return Passage(source, revision, segment)

    def link(
        self,
        claim: Claim,
        passage: Passage,
        *,
        quote: str | None,
        note: str | None,
        stance: EvidenceStance,
        attached_by: EvidenceAttacher,
        stamp: Stamp,
    ) -> tuple[ClaimEvidence, bool]:
        """Link ``claim`` to ``passage``; the link and whether it is new.

        A passage already linked is not linked twice: the existing link is
        returned as it is.
        """
        quote, note = _checked_inputs(passage, quote, note)
        held = list(
            self._session.scalars(select(ClaimEvidence).where(ClaimEvidence.claim_id == claim.id))
        )
        ordinal = None if passage.segment is None else passage.segment.ordinal
        for existing in held:
            if (existing.source_id, existing.source_revision_ordinal, existing.segment_ordinal) == (
                passage.source.id,
                passage.revision.ordinal,
                ordinal,
            ):
                return existing, False
        if len(held) >= MAX_EVIDENCE_PER_CLAIM:
            raise EvidenceLimitReached()
        evidence = ClaimEvidence(
            id=uuid.uuid4().hex,
            claim_id=claim.id,
            source_id=passage.source.id,
            source_revision_ordinal=passage.revision.ordinal,
            segment_ordinal=ordinal,
            segment_text_hash=None if passage.segment is None else passage.segment.text_hash,
            quote=quote,
            note=note,
            stance=stance,
            attached_by=attached_by,
            stale=False,
            created_at=stamp.now,
        )
        self._session.add(evidence)
        who = "You" if attached_by is EvidenceAttacher.AUTHOR else "A check"
        locator = None if passage.segment is None else passage.segment.locator
        History(self._session, claim.article_id).add(
            claim,
            EventKind.EVIDENCE_ATTACHED,
            f"{who} linked {passage.source.name}, {locator_in_words(locator)}.",
            stamp,
        )
        return evidence, True

    def attach_by_author(
        self,
        claim: Claim,
        passage: Passage,
        *,
        quote: str | None,
        note: str | None,
        stamp: Stamp,
    ) -> bool:
        """The writer links a passage. Whether the link is new.

        A passage the claim has not been checked against leaves it waiting for a
        check; a whole file that cannot be checked is all the writer can offer.
        A resolved claim stays resolved.
        """
        _, created = self.link(
            claim,
            passage,
            quote=quote,
            note=note,
            stance=EvidenceStance.CITED,
            attached_by=EvidenceAttacher.AUTHOR,
            stamp=stamp,
        )
        if created and claim.state is not ClaimState.RESOLVED:
            if passage.segment is None:
                move(claim, ClaimState.EVIDENCE_LINKED, LINKED_BY_HAND, stamp.now)
            else:
                move(claim, ClaimState.NEEDS_RECHECKING, NOT_CHECKED_YET, stamp.now)
        return created

    def remove(self, claim: Claim, evidence_id: str, stamp: Stamp) -> None:
        """Take a link off the claim."""
        views = ClaimLedger(self._session).evidence(
            ClaimEvidence.id == evidence_id, ClaimEvidence.claim_id == claim.id
        )
        if not views:
            raise NoSuchEvidence()
        (view,) = views[claim.id]
        self._session.delete(view.evidence)
        if claim.state in (ClaimState.EVIDENCE_LINKED, ClaimState.CONTRADICTED):
            move(claim, ClaimState.NEEDS_RECHECKING, LINK_REMOVED, stamp.now)
        locator = None if view.segment is None else view.segment.locator
        History(self._session, claim.article_id).add(
            claim,
            EventKind.EVIDENCE_REMOVED,
            f"You removed the link to {view.source_name}, {locator_in_words(locator)}.",
            stamp,
        )


def _trimmed(text: str | None) -> str | None:
    """``text`` without the whitespace around it, or ``None`` if nothing else is left."""
    if text is None:
        return None
    return text.strip() or None


def _checked_inputs(
    passage: Passage, quote: str | None, note: str | None
) -> tuple[str | None, str | None]:
    """The quote and note as they are kept, or the refusal that says what is wrong with them."""
    quote = _trimmed(quote)
    note = _trimmed(note)
    if note is not None and len(note) > MAX_FILE_NOTE_LENGTH:
        raise InvalidInput(
            f"The note can be up to {MAX_FILE_NOTE_LENGTH} characters.", field="note"
        )
    if passage.segment is None:
        if note is None:
            raise InvalidInput(
                "Say what the file shows, so the link means something.", field="note"
            )
        if quote is not None:
            raise InvalidInput(
                "A whole file cannot be quoted. Describe it in the note.", field="quote"
            )
        return None, note
    if quote is not None and normalise(quote) not in normalise(passage.segment.text):
        raise InvalidInput("That quote does not appear in the passage.", field="quote")
    return quote, note


__all__ = [
    "LINKED_BY_HAND",
    "LINK_REMOVED",
    "NOT_CHECKED_YET",
    "EvidenceLinks",
    "Passage",
    "locator_in_words",
]
