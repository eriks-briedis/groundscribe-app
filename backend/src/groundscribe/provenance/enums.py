"""Provenance enumerations.

The fixed vocabularies every provenance record routes on. :class:`~enum.StrEnum`s
so the stored value is a stable, human-readable string — records must stay
legible long after the code that wrote them changed.

Because these values are written verbatim into persisted records, renaming a
member is a breaking change to history already on disk; the tests pin each
vocabulary exhaustively for exactly that reason.
"""

from __future__ import annotations

from enum import StrEnum


class OperationStatus(StrEnum):
    """Lifecycle of an operation.

    ``FAILED`` and ``CANCELLED`` are deliberately distinct: one is the system
    giving up, the other a human stopping the work. Both keep whatever was
    recorded beneath them.
    """

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RetryType(StrEnum):
    """Why a follow-up model invocation was made.

    Retries are *typed*: a bare attempt count cannot distinguish "the provider
    was rate-limiting us" from "the model kept emitting an invalid enum", and
    those demand different fixes.
    """

    NETWORK = "network"
    RATE_LIMIT = "rate_limit"
    PROVIDER_ERROR = "provider_error"
    INVALID_SCHEMA = "invalid_schema"
    CONTENT_REPAIR = "content_repair"


class InvocationOutcome(StrEnum):
    """How a single model invocation ended.

    ``INVALID_JSON`` and ``INVALID_SCHEMA`` are separate because a response can
    be useful yet unparseable, or parseable yet non-conforming; both are
    preserved alongside their repaired successor rather than discarded.

    ``TRUNCATED`` is separate from both for the same reason and a sharper one: a
    body the provider stopped mid-value parses as neither, and it is the only
    content outcome no retry can fix. The model did not answer badly — it was cut
    off — so the remedy is the output budget, not another attempt.
    """

    ACCEPTED = "accepted"
    INVALID_JSON = "invalid_json"
    INVALID_SCHEMA = "invalid_schema"
    TRUNCATED = "truncated"
    REFUSED = "refused"
    TIMEOUT = "timeout"
    PROVIDER_ERROR = "provider_error"
    RATE_LIMITED = "rate_limited"
    CANCELLED = "cancelled"


__all__ = ["InvocationOutcome", "OperationStatus", "RetryType"]
