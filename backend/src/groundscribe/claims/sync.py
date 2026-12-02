"""Reconciling the claims of an article with its document, on every save and restore.

The document says which sentences are claims, by id. This module makes the
rows agree with it and nothing more: it never calls a model, never decides
whether a sentence is supported, and never fails a save. What it does is keep
a judgement for as long as its words stand and drop it when the words change.

The work is proportional to the number of claims and takes a bounded number of
queries: the article's claims are read once, and so is whatever else is needed.
"""

from __future__ import annotations

from datetime import datetime
from itertools import batched

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.claims.enums import (
    CheckOutcome,
    ClaimKind,
    ClaimOrigin,
    ClaimState,
    EventActor,
    EventKind,
)
from groundscribe.claims.hashing import claim_hash
from groundscribe.claims.history import History, Stamp
from groundscribe.claims.ledger import CLAIM_ID, clear_resolution, move
from groundscribe.claims.models import Claim, ClaimEvidence
from groundscribe.document import Annotation, Document, extract_annotations
from groundscribe.projects.models import Article

EDITED_REASON = "The sentence was changed after it was last checked."

#: States that hold a judgement a change of words ends.
_JUDGED = frozenset({ClaimState.EVIDENCE_LINKED, ClaimState.UNSUPPORTED, ClaimState.CONTRADICTED})

#: Ids looked up by one query.
_LOOKUP_BATCH = 1000


def reconcile(
    session: Session, article: Article, document: Document, revision_ordinal: int, now: datetime
) -> None:
    """Bring the article's claims in step with ``document``, its new current one.

    ``revision_ordinal`` is the head revision the document now belongs to, and
    goes on every event. Runs in the save's transaction, under the article's
    lock.
    """
    _Reconciliation(session, article, Stamp(now, revision_ordinal, EventActor.AUTHOR)).run(document)


class _Reconciliation:
    def __init__(self, session: Session, article: Article, stamp: Stamp) -> None:
        self._session = session
        self._article = article
        self._stamp = stamp
        self._history = History(session, article.id)
        self._with_stale_evidence: set[str] = set()

    def run(self, document: Document) -> None:
        marked = {
            annotation.id: annotation
            for annotation in extract_annotations(document)
            # An id of any other shape was not handed out by the editor.
            if annotation.kind == "claim" and CLAIM_ID.fullmatch(annotation.id)
        }
        known = {
            claim.id: claim
            for claim in self._session.scalars(
                select(Claim).where(Claim.article_id == self._article.id)
            )
        }
        elsewhere = self._owned_elsewhere(marked.keys() - known.keys())
        hashes = {claim_id: claim_hash(annotation.text) for claim_id, annotation in marked.items()}
        self._with_stale_evidence = self._stale_among(known, hashes)
        for claim_id, annotation in marked.items():
            claim = known.get(claim_id)
            if claim is not None:
                self._update(claim, annotation, hashes[claim_id])
            elif claim_id not in elsewhere:
                self._create(annotation, hashes[claim_id])
        for claim in known.values():
            if claim.attached and claim.id not in marked:
                self._detach(claim)

    def _owned_elsewhere(self, ids: set[str]) -> set[str]:
        """Which of ``ids`` are claims of other articles, whose marks are not this article's."""
        found: set[str] = set()
        for batch in batched(sorted(ids), _LOOKUP_BATCH):
            found.update(self._session.scalars(select(Claim.id).where(Claim.id.in_(batch))))
        return found

    def _stale_among(self, known: dict[str, Claim], hashes: dict[str, str]) -> set[str]:
        """Of the claims whose words are back as they were checked, those with stale evidence."""
        returning = [
            claim.id
            for claim_id, new_hash in hashes.items()
            if (claim := known.get(claim_id)) is not None
            and new_hash != claim.text_hash
            and _outcome_if_undone(claim, new_hash) is not None
        ]
        found: set[str] = set()
        for batch in batched(returning, _LOOKUP_BATCH):
            found.update(
                self._session.scalars(
                    select(ClaimEvidence.claim_id)
                    .where(ClaimEvidence.claim_id.in_(batch), ClaimEvidence.stale)
                    .distinct()
                )
            )
        return found

    def _create(self, annotation: Annotation, text_hash: str) -> None:
        now = self._stamp.now
        claim = Claim(
            id=annotation.id,
            article_id=self._article.id,
            text=annotation.text,
            text_hash=text_hash,
            state=ClaimState.UNCHECKED,
            kind=ClaimKind.UNKNOWN,
            origin=ClaimOrigin.AUTHOR,
            attached=True,
            created_at=now,
            updated_at=now,
        )
        self._session.add(claim)
        self._history.created(claim, "Marked as a claim.", self._stamp)

    def _update(self, claim: Claim, annotation: Annotation, text_hash: str) -> None:
        if not claim.attached:
            self._attach(claim)
        if text_hash == claim.text_hash:
            # Moved or reformatted: the words are the same, so the judgement stands.
            claim.text = annotation.text
            return
        self._edit(claim, annotation.text, text_hash)

    def _attach(self, claim: Claim) -> None:
        # A claim never detached was never in the document: its mark is being placed.
        returning = claim.detached_at is not None
        claim.attached = True
        claim.detached_at = None
        claim.pending_anchor = None
        claim.updated_at = self._stamp.now
        if returning:
            self._history.add(
                claim, EventKind.REATTACHED, "The sentence is back in the article.", self._stamp
            )

    def _edit(self, claim: Claim, text: str, text_hash: str) -> None:
        previous = claim.state
        undone = _outcome_if_undone(claim, text_hash)
        claim.text = text
        claim.text_hash = text_hash
        if undone is not None and claim.id not in self._with_stale_evidence:
            move(claim, undone.state, claim.checked_reason, self._stamp.now)
            self._edited(claim, "The sentence is as it was when it was last checked.")
            return
        had_judgement = previous in _JUDGED or previous is ClaimState.RESOLVED
        self._edited(
            claim,
            "You changed the sentence. The earlier judgement no longer applied."
            if had_judgement
            else "You changed the sentence.",
        )
        if previous is ClaimState.RESOLVED:
            move(claim, ClaimState.NEEDS_RECHECKING, EDITED_REASON, self._stamp.now)
            clear_resolution(claim)
            self._history.add(
                claim,
                EventKind.REOPENED,
                "You changed the sentence, so the finding is open again.",
                self._stamp,
            )
        elif previous in _JUDGED:
            move(claim, ClaimState.NEEDS_RECHECKING, EDITED_REASON, self._stamp.now)

    def _edited(self, claim: Claim, summary: str) -> None:
        claim.updated_at = self._stamp.now
        self._history.add(claim, EventKind.EDITED, summary, self._stamp)

    def _detach(self, claim: Claim) -> None:
        claim.attached = False
        claim.detached_at = self._stamp.now
        claim.updated_at = self._stamp.now
        self._history.add(
            claim, EventKind.DETACHED, "The sentence was removed from the article.", self._stamp
        )


def _outcome_if_undone(claim: Claim, text_hash: str) -> CheckOutcome | None:
    """What the last check found, if the claim awaits a recheck only for its words, now undone.

    The reason is what tells an edit from the other causes, a changed source or a
    link nobody has checked, which a change of words back does not undo.
    """
    if (
        claim.state is ClaimState.NEEDS_RECHECKING
        and claim.reason == EDITED_REASON
        and claim.checked_text_hash == text_hash
    ):
        return claim.checked_state
    return None


__all__ = ["EDITED_REASON", "reconcile"]
