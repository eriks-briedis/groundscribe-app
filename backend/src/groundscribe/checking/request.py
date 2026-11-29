"""What a check covers, and asking for one.

A request names a scope: the whole article (find new claims, judge every claim
not resolved), only the claims whose answer may have changed (a new source can help
the ones found unsupported), or exactly the claims the writer names. It becomes the
payload of a ``check_claims`` job.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.checking.limits import MAX_CHECKS_PER_MINUTE, MAX_CLAIM_IDS
from groundscribe.claims.enums import ClaimState
from groundscribe.claims.errors import TooManyChecks
from groundscribe.db import lock_row
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project

if TYPE_CHECKING:
    from groundscribe.checking.snapshot import ClaimView

CHECK_CLAIMS = "check_claims"

_WINDOW = timedelta(minutes=1)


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

    def judges(self, claim: ClaimView, sources_ready_at: datetime | None) -> bool:
        """Whether the claim is to be judged. A resolved claim is only judged when named.

        ``sources_ready_at`` is when the newest text of the project's sources was
        read. Under ``open`` a claim is judged again only if something may have
        changed the answer, see :func:`_may_have_a_new_answer`.
        """
        match self.scope:
            case CheckScope.ALL:
                return claim.state is not ClaimState.RESOLVED
            case CheckScope.OPEN:
                return _may_have_a_new_answer(claim, sources_ready_at)
            case CheckScope.CLAIMS:
                return claim.id in self.claim_ids


def _may_have_a_new_answer(claim: ClaimView, sources_ready_at: datetime | None) -> bool:
    """Whether judging the claim again could end differently, so an ``open`` check does it.

    - Out of date: yes, that is what a check is for.
    - Never assessed: yes, nothing is known of it.
    - Found unsupported, or read as not a factual claim: only if a source was read
      after that assessment (a new source can hold what was missing), or the
      claim's words or links are not what the assessment had.
    - Anything else (supported, contradicted, resolved): no.
    """
    if claim.state is ClaimState.NEEDS_RECHECKING:
        return True
    if claim.checked_at is None:
        return claim.state is ClaimState.UNCHECKED
    if claim.state not in (ClaimState.UNSUPPORTED, ClaimState.UNCHECKED):
        return False
    return (
        (sources_ready_at is not None and sources_ready_at > claim.checked_at)
        or claim.text_hash != claim.checked_text_hash
        or (claim.linked_at is not None and claim.linked_at > claim.checked_at)
    )


def enqueue_check(
    session: Session, project: Project, request: CheckRequest, *, clock: Clock
) -> Job:
    """Queue a check of the project, or hand back the one already waiting or running.

    A check still waiting is replaced by this newer request. One already
    running is not interrupted, and is what is returned: it has read the article
    as it was, and the next request after a pause covers what changed since.
    Refused with :class:`TooManyChecks` after ``MAX_CHECKS_PER_MINUTE`` requests
    in the last minute. Takes the project's row lock, so a second request made at
    the same moment waits and is then handed the first one's job.
    """
    # One request at a time per article: two tabs asking at once would both find no
    # active check, and the second would meet the unique key of the first.
    lock_row(session, project)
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
