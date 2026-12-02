"""A claim's history: lines in plain words, only ever added, numbered per claim."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from groundscribe.claims.enums import EventActor, EventKind
from groundscribe.claims.models import Claim, ClaimEvent


@dataclass(frozen=True)
class Stamp:
    """When something happened to claims, at which revision of the article, and who caused it."""

    now: datetime
    revision_ordinal: int | None
    actor: EventActor


class History:
    """Writes the events of one article's claims. Bound to a session; never commits.

    The next number of each claim is read once, for the whole article, the
    first time an older claim needs one: a save that touches hundreds of
    claims asks the database once, not once per claim.
    """

    def __init__(self, session: Session, article_id: str) -> None:
        self._session = session
        self._article_id = article_id
        self._last: dict[str, int] = {}
        self._loaded = False

    def created(self, claim: Claim, summary: str, stamp: Stamp) -> None:
        """The first event of a claim made just now."""
        self._last[claim.id] = 0
        self.add(claim, EventKind.CREATED, summary, stamp)

    def add(self, claim: Claim, kind: EventKind, summary: str, stamp: Stamp) -> None:
        if claim.id not in self._last and not self._loaded:
            self._load()
        self._last[claim.id] = sequence = self._last.get(claim.id, 0) + 1
        self._session.add(
            ClaimEvent(
                id=uuid.uuid4().hex,
                claim_id=claim.id,
                sequence=sequence,
                kind=kind,
                revision_ordinal=stamp.revision_ordinal,
                actor=stamp.actor,
                summary=summary,
                created_at=stamp.now,
            )
        )

    def of(self, claim: Claim) -> list[ClaimEvent]:
        """The claim's events, oldest first."""
        return list(
            self._session.scalars(
                select(ClaimEvent)
                .where(ClaimEvent.claim_id == claim.id)
                .order_by(ClaimEvent.sequence)
            )
        )

    def _load(self) -> None:
        rows = self._session.execute(
            select(ClaimEvent.claim_id, func.max(ClaimEvent.sequence))
            .join(Claim, Claim.id == ClaimEvent.claim_id)
            .where(Claim.article_id == self._article_id)
            .group_by(ClaimEvent.claim_id)
        )
        for claim_id, last in rows:
            self._last.setdefault(claim_id, last)
        self._loaded = True


__all__ = ["History", "Stamp"]
