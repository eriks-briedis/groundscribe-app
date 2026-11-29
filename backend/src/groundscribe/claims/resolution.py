"""The writer deciding to keep a sentence as written, and changing their mind.

A resolution is the writer's call, not a finding that the sentence is
supported: the claim says so ("You kept this as written"), keeps the writer's
reason and note, and stays in the history. It ends when the sentence or the
source passage changes, or when the writer reopens it.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.accounts.errors import InvalidInput
from groundscribe.claims.enums import ClaimState, EventKind, ResolutionReason
from groundscribe.claims.errors import NotResolvable, NotResolved
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import clear_resolution, move
from groundscribe.claims.limits import MAX_NOTE_LENGTH
from groundscribe.claims.models import Claim

REOPENED_BY_WRITER = "Reopened by you."

_SENTENCES = {
    ResolutionReason.SOURCE_WRONG: "You kept this as written: the source is wrong or out of date.",
    ResolutionReason.EVIDENCE_ELSEWHERE: (
        "You kept this as written: you have evidence that cannot be added as a source."
    ),
    ResolutionReason.INTERPRETATION: (
        "You kept this as written: it is your interpretation, not a factual claim."
    ),
    ResolutionReason.OTHER: "You kept this as written.",
}

#: What a writer may resolve: a finding, or a claim nobody has assessed.
_OPEN = frozenset(
    {
        ClaimState.UNSUPPORTED,
        ClaimState.CONTRADICTED,
        ClaimState.NEEDS_RECHECKING,
        ClaimState.UNCHECKED,
    }
)


def resolve(
    session: Session, claim: Claim, reason: ResolutionReason, note: str | None, stamp: Stamp
) -> None:
    """Keep the sentence as written, for ``reason`` and an optional ``note``."""
    if claim.state not in _OPEN:
        raise NotResolvable()
    note = None if note is None else note.strip() or None
    if note is None and reason is ResolutionReason.OTHER:
        raise InvalidInput("Say why the sentence stays.", field="note")
    if note is not None and len(note) > MAX_NOTE_LENGTH:
        raise InvalidInput(f"The note can be up to {MAX_NOTE_LENGTH} characters.", field="note")
    sentence = _SENTENCES[reason]
    move(claim, ClaimState.RESOLVED, sentence, stamp.now)
    claim.resolved_reason = reason
    claim.resolved_note = note
    claim.resolved_at = stamp.now
    claim.resolved_text_hash = claim.text_hash
    summary = sentence if note is None else f"{sentence} Your note: {note}"
    History(session, claim.project_id).add(claim, EventKind.RESOLVED, summary, stamp)


def reopen(session: Session, claim: Claim, stamp: Stamp) -> None:
    """Open a resolved claim again, to be checked."""
    if claim.state is not ClaimState.RESOLVED:
        raise NotResolved()
    move(claim, ClaimState.NEEDS_RECHECKING, REOPENED_BY_WRITER, stamp.now)
    clear_resolution(claim)
    History(session, claim.project_id).add(
        claim, EventKind.REOPENED, "You reopened the finding.", stamp
    )


__all__ = ["REOPENED_BY_WRITER", "reopen", "resolve"]
