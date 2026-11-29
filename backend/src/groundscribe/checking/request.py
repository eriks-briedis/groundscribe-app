"""What a check covers, and asking for one.

A request names a scope: the whole article (find new claims, judge every claim
still open), only the claims that are open (so a newly added source can help),
or exactly the claims the writer names. It becomes the payload of a
``check_claims`` job.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.checking.limits import MAX_CHECKS_PER_MINUTE, MAX_CLAIM_IDS
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.errors import TooManyChecks
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

CHECK_CLAIMS = "check_claims"

_WINDOW = timedelta(minutes=1)

#: What "open" means: no assessment, an out-of-date one, or no support found.
_OPEN = frozenset({ClaimState.UNCHECKED, ClaimState.NEEDS_RECHECKING, ClaimState.UNSUPPORTED})


def check_key(project_id: str) -> str:
    """What makes two requests the same work: one live check per project."""
    return f"check:{project_id}"


class CheckScope(StrEnum):
    ALL = "all"
    OPEN = "open"
    CLAIMS = "claims"


@dataclass(frozen=True)
class CheckRequest:
    scope: CheckScope
    #: The claims named, for the ``claims`` scope; empty otherwise.
    claim_ids: tuple[str, ...] = ()

    @classmethod
    def of(cls, scope: CheckScope, claim_ids: Sequence[str] | None) -> CheckRequest:
        """The request, or the refusal that says what is wrong with ``claim_ids``."""
        if scope is not CheckScope.CLAIMS:
            if claim_ids is not None:
                raise InvalidInput(
                    "Only a check of named claims takes claim ids.", field="claim_ids"
                )
            return cls(scope)
        if claim_ids is None or not 1 <= len(claim_ids) <= MAX_CLAIM_IDS:
            raise InvalidInput(f"Name 1 to {MAX_CLAIM_IDS} claims to check.", field="claim_ids")
        return cls(scope, tuple(dict.fromkeys(claim_ids)))

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> CheckRequest:
        return cls(CheckScope(payload["scope"]), tuple(payload["claim_ids"]))

    def payload(self) -> dict[str, Any]:
        return {"scope": self.scope.value, "claim_ids": list(self.claim_ids)}

    @property
    def finds_new_claims(self) -> bool:
        return self.scope is CheckScope.ALL

    def judges(self, claim_id: str, state: ClaimState) -> bool:
        """Whether the claim is to be judged. A resolved claim is only judged when named."""
        match self.scope:
            case CheckScope.ALL:
                return state is not ClaimState.RESOLVED
            case CheckScope.OPEN:
                return state in _OPEN
            case CheckScope.CLAIMS:
                return claim_id in self.claim_ids


def enqueue_check(
    session: Session, project: Project, request: CheckRequest, *, clock: Clock
) -> Job:
    """Queue a check of the project, or hand back the one already waiting or running.

    A check still waiting is replaced by this newer request. One already
    running is not interrupted, and is what is returned: it has read the article
    as it was, and the next request after a pause covers what changed since.
    Refused with :class:`TooManyChecks` after ``MAX_CHECKS_PER_MINUTE`` requests
    in the last minute.
    """
    now = clock()
    recent = list(
        session.scalars(
            select(Job.created_at)
            .where(
                Job.kind == CHECK_CLAIMS,
                Job.project_id == project.id,
                Job.created_at > now - _WINDOW,
            )
            .order_by(Job.created_at)
        )
    )
    if len(recent) >= MAX_CHECKS_PER_MINUTE:
        raise TooManyChecks(recent[0] + _WINDOW - now)
    return JobQueue(session, clock=clock).enqueue(
        kind=CHECK_CLAIMS,
        payload=request.payload(),
        dedupe_key=check_key(project.id),
        user_id=project.user_id,
        project_id=project.id,
        supersede=True,
    )


__all__ = ["CHECK_CLAIMS", "CheckRequest", "CheckScope", "check_key", "enqueue_check"]
