"""Everything a check reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open
meanwhile, so the check works from this picture of the article and its sources
and says which revision it was taken at. Whatever changed afterwards is the
business of :mod:`groundscribe.checking.apply`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.evidence import locator_in_words
from groundscribe.claims.ledger import ClaimLedger
from groundscribe.claims.models import Claim, PendingAnchor
from groundscribe.connections.store import ConnectionStore
from groundscribe.connections.targets import PreparedModel, prepare_model
from groundscribe.document import Document
from groundscribe.projects.models import Project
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


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    #: The article revision the check reads.
    revision_ordinal: int
    document: Document
    claims: tuple[ClaimView, ...]
    #: Where proposals not yet marked in the article should be marked.
    pending: tuple[PendingAnchor, ...]
    segments: tuple[Segment, ...]
    model: PreparedModel
    connection_name: str

    @property
    def checked_by(self) -> str:
        return f"{self.model.target.model} via {self.connection_name}"


def take_snapshot(
    session: Session, runtime: Runtime, *, user_id: str, project_id: str | None
) -> Snapshot | None:
    """The project as the check reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection.
    """
    project = None if project_id is None else session.get(Project, project_id)
    if project is None or project.user_id != user_id:
        return None
    ledger = ClaimLedger(session)
    revisions = RevisionLog(session, runtime.blobs)
    head = revisions.head(project)
    claims = ledger.listing(project)
    linked = ledger.evidence(Claim.project_id == project.id, Claim.attached.is_(True))
    return Snapshot(
        user_id=user_id,
        project_id=project.id,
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
            )
            for claim in claims
            if claim.attached
        ),
        pending=tuple(
            claim.pending_anchor
            for claim in claims
            if ledger.is_pending(claim) and claim.pending_anchor is not None
        ),
        segments=_segments(session, project),
        model=prepare_model(session, runtime, user_id),
        connection_name=ConnectionStore(session, secrets=runtime.secrets, clock=runtime.clock)
        .required(user_id)
        .name,
    )


def _segments(session: Session, project: Project) -> tuple[Segment, ...]:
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
            Source.project_id == project.id,
            Source.role == SourceRole.SOURCE,
            SourceRevision.status == RevisionStatus.READY,
        )
        .order_by(Source.id, SourceSegment.ordinal)
    )
    return tuple(Segment(*row) for row in rows)


__all__ = ["ClaimView", "Segment", "Snapshot", "take_snapshot"]
