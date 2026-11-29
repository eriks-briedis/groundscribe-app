"""Claim enumerations, stored by value."""

from __future__ import annotations

from enum import StrEnum


class ClaimState(StrEnum):
    """What the writer is told about a claim."""

    #: No current assessment.
    UNCHECKED = "unchecked"
    #: Supporting material is attached. A link does not certify support.
    EVIDENCE_LINKED = "evidence_linked"
    #: The claim or its source changed after the last assessment.
    NEEDS_RECHECKING = "needs_rechecking"
    #: No adequate support was found in the supplied material.
    UNSUPPORTED = "unsupported"
    #: Supplied evidence appears to disagree.
    CONTRADICTED = "contradicted"
    #: The writer decided to keep the sentence as it is.
    RESOLVED = "resolved"


class CheckOutcome(StrEnum):
    """What an assessment found: the states a check can leave a claim in."""

    UNCHECKED = "unchecked"
    EVIDENCE_LINKED = "evidence_linked"
    UNSUPPORTED = "unsupported"
    CONTRADICTED = "contradicted"

    @property
    def state(self) -> ClaimState:
        return ClaimState(self.value)


class ClaimKind(StrEnum):
    """What sort of sentence it is; only factual claims are checked."""

    FACTUAL = "factual"
    OPINION = "opinion"
    INTERPRETATION = "interpretation"
    QUOTATION = "quotation"
    FIGURATIVE = "figurative"
    UNKNOWN = "unknown"


class ClaimOrigin(StrEnum):
    """Who made the claim."""

    AUTHOR = "author"
    MODEL_DRAFT = "model_draft"
    MODEL_CHECK = "model_check"


class ResolutionReason(StrEnum):
    """Why the writer kept the sentence as written."""

    SOURCE_WRONG = "source_wrong"
    EVIDENCE_ELSEWHERE = "evidence_elsewhere"
    INTERPRETATION = "interpretation"
    OTHER = "other"


class EvidenceStance(StrEnum):
    """How a linked passage relates to the claim."""

    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    #: Linked by the writer and not assessed.
    CITED = "cited"


class EvidenceAttacher(StrEnum):
    """Who linked the passage."""

    AUTHOR = "author"
    MODEL = "model"


class EventKind(StrEnum):
    """What happened to a claim, for its history."""

    CREATED = "created"
    EDITED = "edited"
    CHECKED = "checked"
    EVIDENCE_ATTACHED = "evidence_attached"
    EVIDENCE_REMOVED = "evidence_removed"
    SOURCE_CHANGED = "source_changed"
    RESOLVED = "resolved"
    REOPENED = "reopened"
    DETACHED = "detached"
    REATTACHED = "reattached"


class EventActor(StrEnum):
    """Who or what caused an event."""

    AUTHOR = "author"
    MODEL = "model"
    SYSTEM = "system"


__all__ = [
    "CheckOutcome",
    "ClaimKind",
    "ClaimOrigin",
    "ClaimState",
    "EventActor",
    "EventKind",
    "EvidenceAttacher",
    "EvidenceStance",
    "ResolutionReason",
]
