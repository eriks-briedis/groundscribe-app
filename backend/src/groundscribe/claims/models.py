"""The claim, claim evidence and claim event tables."""

from __future__ import annotations

from datetime import datetime
from typing import TypedDict

from sqlalchemy import JSON as JSONColumn
from sqlalchemy import Boolean, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.claims.enums import (
    CheckOutcome,
    ClaimKind,
    ClaimOrigin,
    ClaimState,
    EventActor,
    EventKind,
    EvidenceAttacher,
    EvidenceStance,
    ResolutionReason,
)
from groundscribe.db import Base, UTCDateTime, enum_column
from groundscribe.projects.models import Project
from groundscribe.sources.models import Source


class PendingAnchor(TypedDict):
    """Where a claim should be marked: a block and a range of its plain text, in UTF-16 offsets."""

    block_id: str
    start: int
    end: int
    quote: str


class Claim(Base):
    """A factual passage of an article and everything known about it.

    ``id`` is the ``claimId`` of the mark in the document, so it is unique
    across projects; a mark whose id belongs to another project's claim is not
    this project's. ``text`` and ``text_hash`` are the wording as of the last
    reconciliation with the document: changing the words changes the hash,
    which is what ends an earlier judgement.

    ``attached`` says the mark is in the project's current document. A claim
    whose mark was removed keeps its state, evidence and history, so undoing
    the removal brings it back as it was.

    ``pending_anchor`` is where a claim that is not marked yet should be
    marked.

    The ``checked_*`` columns describe the last assessment; ``checked_state``
    and ``checked_reason`` are what it concluded, kept so that changing a
    sentence back to the words that were assessed restores them.
    """

    __tablename__ = "claims"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey(Project.id, name="fk_claims_project_id_projects", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    text: Mapped[str] = mapped_column(String, nullable=False)
    text_hash: Mapped[str] = mapped_column(String, nullable=False)
    state: Mapped[ClaimState] = mapped_column(enum_column(ClaimState), nullable=False)
    kind: Mapped[ClaimKind] = mapped_column(
        enum_column(ClaimKind), nullable=False, default=ClaimKind.UNKNOWN
    )
    origin: Mapped[ClaimOrigin] = mapped_column(enum_column(ClaimOrigin), nullable=False)
    reason: Mapped[str | None] = mapped_column(String, nullable=True)
    attached: Mapped[bool] = mapped_column(Boolean, nullable=False)
    detached_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    pending_anchor: Mapped[PendingAnchor | None] = mapped_column(
        JSONColumn(none_as_null=True), nullable=True
    )
    checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    checked_revision_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    checked_text_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    checked_by: Mapped[str | None] = mapped_column(String, nullable=True)
    checked_state: Mapped[CheckOutcome | None] = mapped_column(
        enum_column(CheckOutcome), nullable=True
    )
    checked_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    resolved_reason: Mapped[ResolutionReason | None] = mapped_column(
        enum_column(ResolutionReason), nullable=True
    )
    resolved_note: Mapped[str | None] = mapped_column(String, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    resolved_text_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class ClaimEvidence(Base):
    """A link from a claim to a passage of a source.

    The passage is named by source, revision and segment ordinal, with the
    segment's text hash as it was when linked: a replaced source is compared by
    that hash. A null ``segment_ordinal`` links the whole file, for one that
    cannot be read as text; ``note`` then says what it shows.

    ``stale`` says the passage no longer exists unchanged in the source's
    current revision.

    A link the writer made is theirs whatever a check finds: it stays
    ``attached_by`` the author and is never removed by a check. While a check
    rests its verdict on it, ``stance`` is what the check found (``supports`` or
    ``contradicts``) and ``quote`` the words it verified, and ``author_quote``
    keeps the writer's own quote (``None`` if they gave none), which comes back
    with stance ``cited`` once a check no longer rests on the link.
    """

    __tablename__ = "claim_evidence"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    claim_id: Mapped[str] = mapped_column(
        ForeignKey(Claim.id, name="fk_claim_evidence_claim_id_claims", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_id: Mapped[str] = mapped_column(
        ForeignKey(Source.id, name="fk_claim_evidence_source_id_sources", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    source_revision_ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    segment_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    segment_text_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    quote: Mapped[str | None] = mapped_column(String, nullable=True)
    author_quote: Mapped[str | None] = mapped_column(String, nullable=True)
    note: Mapped[str | None] = mapped_column(String, nullable=True)
    stance: Mapped[EvidenceStance] = mapped_column(enum_column(EvidenceStance), nullable=False)
    attached_by: Mapped[EvidenceAttacher] = mapped_column(
        enum_column(EvidenceAttacher), nullable=False
    )
    stale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


class ClaimEvent(Base):
    """One line of a claim's history, in plain words. Only ever added."""

    __tablename__ = "claim_events"
    __table_args__ = (
        UniqueConstraint("claim_id", "sequence", name="uq_claim_events_claim_sequence"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    claim_id: Mapped[str] = mapped_column(
        ForeignKey(Claim.id, name="fk_claim_events_claim_id_claims", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[EventKind] = mapped_column(enum_column(EventKind), nullable=False)
    revision_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor: Mapped[EventActor] = mapped_column(enum_column(EventActor), nullable=False)
    summary: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


__all__ = ["Claim", "ClaimEvent", "ClaimEvidence", "PendingAnchor"]
