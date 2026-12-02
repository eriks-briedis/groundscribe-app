"""Everything a check reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open
meanwhile, so the check works from this picture of the article and its sources
and says which revision it was taken at. Whatever changed afterwards is the
business of :mod:`groundscribe.checking.apply`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.evidence import locator_in_words
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim, PendingAnchor
from groundscribe.connections.targets import SavedConnection, read_connection
from groundscribe.document import Document
from groundscribe.projects.access import article_of_user
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.enums import RevisionStatus, SourceRole
from groundscribe.sources.models import Source, SourceRevision, SourceSegment


@dataclass(frozen=True)
class Segment:
    """A passage of a source's current revision, and where it came from."""

    source_id: str
    source_name: str
    revision_ordinal: int
    ordinal: int
    text: str
    locator: dict[str, Any]

    @property
    def location(self) -> str:
        return locator_in_words(self.locator)


@dataclass(frozen=True)
class ClaimView:
    """A claim of the article as the check found it."""

    id: str
    text: str
    text_hash: str
    state: ClaimState
    #: The passages linked to it that are still there as they were.
    linked: tuple[Segment, ...]
    #: Every link it had, by id, with whether the link was stale. A result is written
    #: only while the claim has exactly these: a link the writer made or removed since,
    #: or one that went stale, is something the model never saw.
    links: frozenset[tuple[str, bool]] = frozenset()
    #: When it was last assessed; ``None`` if never.
    checked_at: datetime | None = None
    #: The words that assessment was of.
    checked_text_hash: str | None = None
    #: When the newest of its links was made; ``None`` without links.
    linked_at: datetime | None = None


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    article_id: str
    #: The article revision the check reads.
    revision_ordinal: int
    document: Document
    claims: tuple[ClaimView, ...]
    #: Where proposals not yet marked in the article should be marked.
    pending: tuple[PendingAnchor, ...]
    segments: tuple[Segment, ...]
    #: The saved connection as stored. The client is built from it when the snapshot is
    #: done with, so that no transaction is open while the endpoint's host name is resolved.
    connection: SavedConnection
    #: The claim hashes of sentences the writer took out of the article, which a check
    #: does not propose again.
    declined: frozenset[str]
    #: When the newest text of the project's sources was read; ``None`` if none was.
    sources_ready_at: datetime | None
    #: When the snapshot was taken: what the sources and the article were as of.
    taken_at: datetime

    @property
    def checked_by(self) -> str:
        return f"{self.connection.model} via {self.connection.name}"


def take_snapshot(
    session: Session, runtime: Runtime, *, user_id: str, article_id: str | None
) -> Snapshot | None:
    """The article as the check reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    Reads only, and builds no client: it is meant to run in a read transaction.
    """
    article = article_of_user(session, article_id, user_id)
    if article is None:
        return None
    ledger = ClaimLedger(session)
    revisions = RevisionLog(session, runtime.blobs)
    head = revisions.head(article)
    claims = ledger.listing(article)
    linked = ledger.evidence(Claim.article_id == article.id, Claim.attached.is_(True))
    return Snapshot(
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
        revision_ordinal=head.ordinal,
        document=revisions.document(head),
        claims=tuple(
            ClaimView(
                id=claim.id,
                text=claim.text,
                text_hash=claim.text_hash,
                state=claim.state,
                linked=tuple(
                    Segment(
                        view.evidence.source_id,
                        view.source_name,
                        view.evidence.source_revision_ordinal,
                        view.segment.ordinal,
                        view.segment.text,
                        view.segment.locator,
                    )
                    for view in linked.get(claim.id, [])
                    if view.segment is not None and not view.evidence.stale
                ),
                links=frozenset(
                    (view.evidence.id, view.evidence.stale) for view in linked.get(claim.id, [])
                ),
                checked_at=claim.checked_at,
                checked_text_hash=claim.checked_text_hash,
                linked_at=max(
                    (view.evidence.created_at for view in linked.get(claim.id, [])), default=None
                ),
            )
            for claim in claims
            if claim.attached
        ),
        pending=tuple(
            claim.pending_anchor
            for claim in claims
            if ledger.is_pending(claim) and claim.pending_anchor is not None
        ),
        segments=_segments(session, article.project_id),
        connection=read_connection(session, runtime, user_id),
        declined=frozenset(
            session.scalars(
                select(Claim.text_hash).where(
                    Claim.article_id == article.id,
                    Claim.attached.is_(False),
                    Claim.detached_at.is_not(None),
                )
            )
        ),
        sources_ready_at=_sources_ready_at(session, article.project_id),
        taken_at=runtime.clock(),
    )


def _sources_ready_at(session: Session, project_id: str) -> datetime | None:
    """When the newest text among the current revisions of the project's evidence was read."""
    return session.execute(
        select(func.max(SourceRevision.extracted_at))
        .join(Source, Source.current_revision_id == SourceRevision.id)
        .where(
            Source.project_id == project_id,
            Source.role == SourceRole.SOURCE,
            SourceRevision.status == RevisionStatus.READY,
        )
    ).scalar_one()


def _segments(session: Session, project_id: str) -> tuple[Segment, ...]:
    """Every passage of the current revisions of the project's evidence that were read."""
    rows = session.execute(
        select(
            Source.id,
            Source.name,
            SourceRevision.ordinal,
            SourceSegment.ordinal,
            SourceSegment.text,
            SourceSegment.locator,
        )
        .join(SourceRevision, SourceRevision.id == Source.current_revision_id)
        .join(SourceSegment, SourceSegment.revision_id == SourceRevision.id)
        .where(
            Source.project_id == project_id,
            Source.role == SourceRole.SOURCE,
            SourceRevision.status == RevisionStatus.READY,
        )
        .order_by(Source.id, SourceSegment.ordinal)
    )
    return tuple(Segment(*row) for row in rows)


__all__ = ["ClaimView", "Segment", "Snapshot", "take_snapshot"]
