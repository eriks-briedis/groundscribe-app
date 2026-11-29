"""The shapes the claim routes accept and return."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from groundscribe.api.source_schemas import Locator, SearchHit, SourceRef, Text
from groundscribe.checking.request import CheckScope
from groundscribe.claims.enums import (
    ClaimKind,
    ClaimOrigin,
    ClaimState,
    EventActor,
    EventKind,
    EvidenceAttacher,
    EvidenceStance,
    ResolutionReason,
)
from groundscribe.sources.enums import LocatorKind

#: A bound on a quote, far above any valid value; the rules are in the claims package.
Quote = Annotated[str, Field(max_length=10_000)]


class ClaimCounts(BaseModel):
    """How many attached claims are in each state."""

    unchecked: int
    evidence_linked: int
    needs_rechecking: int
    unsupported: int
    contradicted: int
    resolved: int


class PendingAnchor(BaseModel):
    """Where a claim not yet marked in the article should be marked."""

    block_id: str
    #: UTF-16 offsets in the block's plain text.
    start: int
    end: int
    quote: str


class Resolution(BaseModel):
    """The writer's decision to keep the sentence as written."""

    reason: ResolutionReason
    note: str | None
    resolved_at: datetime


class EvidenceOut(BaseModel):
    """A passage of a source linked to a claim."""

    id: str
    source: SourceRef
    source_revision_ordinal: int
    #: ``null`` links the whole file, which cannot be read as text.
    segment_ordinal: int | None
    locator: Locator | None
    locator_kind: LocatorKind
    segment_text: str | None
    #: The exact excerpt of the passage that matters.
    quote: str | None
    #: What a whole file shows, said by the writer.
    note: str | None
    stance: EvidenceStance
    attached_by: EvidenceAttacher
    #: The passage is no longer in the source's current revision as it was.
    stale: bool
    created_at: datetime


class ClaimOut(BaseModel):
    """A claim: what is known about one marked sentence."""

    id: str
    text: str
    state: ClaimState
    kind: ClaimKind
    origin: ClaimOrigin
    #: One or two sentences for the writer saying why the claim is in this state.
    reason: str | None
    #: Its mark is in the current document.
    attached: bool
    pending_anchor: PendingAnchor | None
    checked_at: datetime | None
    #: The article revision that was assessed.
    checked_revision_ordinal: int | None
    checked_by: str | None
    resolution: Resolution | None
    evidence: list[EvidenceOut]
    updated_at: datetime


class ClaimEventOut(BaseModel):
    sequence: int
    kind: EventKind
    #: The article revision that was current at that moment.
    revision_ordinal: int | None
    actor: EventActor
    summary: str
    created_at: datetime


class ClaimDetail(ClaimOut):
    #: Oldest first.
    events: list[ClaimEventOut]


class LastCheck(BaseModel):
    """The newest check of the article that has ended."""

    finished_at: datetime
    #: The article revision it read; ``null`` when it stopped on an error or had no sources.
    revision_ordinal: int | None
    checked: int
    proposed: int
    discarded: int
    #: Why it stopped, as a sentence for the writer; ``null`` when it finished.
    error: str | None


class ClaimCheckState(BaseModel):
    """Where checking the article stands."""

    #: A check that is waiting or running.
    running_job_id: str | None
    last: LastCheck | None


class ClaimList(BaseModel):
    counts: ClaimCounts
    claims: list[ClaimOut]
    #: Claims a check found that are not marked in the article yet, oldest first. The
    #: web app marks each at its ``pending_anchor`` and saves.
    pending: list[ClaimOut]
    check: ClaimCheckState


class CheckClaimsRequest(BaseModel):
    """What a check covers: ``all`` the article, the ``open`` claims, or the named ``claims``."""

    scope: CheckScope
    #: Required, 1 to 200 ids, for ``claims``; must be absent or ``null`` otherwise.
    claim_ids: list[Text] | None = None


class CheckStarted(BaseModel):
    """The job to follow, at ``GET /jobs/{job_id}/events``."""

    job_id: str


class AttachEvidenceRequest(BaseModel):
    source_id: Text
    revision_ordinal: Annotated[int, Field(ge=1, le=2**31 - 1)]
    #: ``null`` links the whole file; ``note`` is then required.
    segment_ordinal: Annotated[int, Field(ge=0, le=2**31 - 1)] | None
    quote: Quote | None = None
    note: Text | None = None


class ResolveClaimRequest(BaseModel):
    reason: ResolutionReason
    #: Up to 1000 characters; required when ``reason`` is ``other``.
    note: Text | None = None


class UnreadableSource(BaseModel):
    """A current revision that has no text, which can still be linked by hand."""

    source: SourceRef
    revision_ordinal: int


class EvidenceCandidates(BaseModel):
    """Where evidence for a claim may be found."""

    #: Passages of the project's sources, best first.
    hits: list[SearchHit]
    unreadable: list[UnreadableSource]


__all__ = [
    "AttachEvidenceRequest",
    "CheckClaimsRequest",
    "CheckStarted",
    "ClaimCheckState",
    "ClaimCounts",
    "ClaimDetail",
    "ClaimEventOut",
    "ClaimList",
    "ClaimOut",
    "EvidenceCandidates",
    "EvidenceOut",
    "LastCheck",
    "PendingAnchor",
    "Resolution",
    "ResolveClaimRequest",
    "UnreadableSource",
]
