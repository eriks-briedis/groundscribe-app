"""Why a claim request was refused.

The refusals reuse the accounts errors' shape: a sentence for the person and,
when it is about one input, its name as ``field``.
"""

from __future__ import annotations

from datetime import timedelta

from groundscribe.accounts.errors import Conflict, NotFound, TooManyAttempts
from groundscribe.claims.limits import MAX_EVIDENCE_PER_CLAIM


class NoSuchClaim(NotFound):
    def __init__(self) -> None:
        super().__init__("No such claim.")


class NoSuchEvidence(NotFound):
    def __init__(self) -> None:
        super().__init__("No such evidence.")


class EvidenceLimitReached(Conflict):
    def __init__(self) -> None:
        super().__init__(
            f"A claim can hold {MAX_EVIDENCE_PER_CLAIM} linked passages. Remove one to add another."
        )


class NotEvidence(Conflict):
    def __init__(self) -> None:
        super().__init__("A draft is not evidence. Make it a source to link its passages.")


class RevisionReplaced(Conflict):
    def __init__(self) -> None:
        super().__init__("That version of the file has been replaced. Link the current one.")


class NotResolvable(Conflict):
    """Only a claim that is open can be resolved."""

    def __init__(self) -> None:
        super().__init__("Only a finding that is open can be resolved.")


class NotResolved(Conflict):
    """Only a resolved claim can be reopened."""

    def __init__(self) -> None:
        super().__init__("This claim has not been resolved, so there is nothing to reopen.")


class NotPending(Conflict):
    """Only a proposal that is not in the article yet can be discarded."""

    def __init__(self) -> None:
        super().__init__(
            "This claim is part of the article. Remove its mark in the editor instead."
        )


class TooManyChecks(TooManyAttempts):
    """Too many checks of one article in the last minute. The API answers 429."""

    def __init__(self, retry_after: timedelta) -> None:
        super().__init__(
            retry_after,
            message="Too many checks in a short time. Wait a moment and try again.",
        )


__all__ = [
    "EvidenceLimitReached",
    "NoSuchClaim",
    "NoSuchEvidence",
    "NotEvidence",
    "NotPending",
    "NotResolvable",
    "NotResolved",
    "RevisionReplaced",
    "TooManyChecks",
]
