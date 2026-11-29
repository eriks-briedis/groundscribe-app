"""The writer's decisions about proposals, applied in order and all or none.

The web app applies an accepted edit in the editor and tells the server;
the server only records it. Each decision is allowed from certain statuses of
a proposal. A decision that is not allowed, or names a proposal that is not the
project's, refuses the whole request: the caller's transaction ends in an error
and rolls back every decision made before it.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from groundscribe.comments.enums import DecisionKind, ProposalStatus
from groundscribe.comments.errors import CannotAccept, CannotMarkStale, CannotReject, CannotUndo
from groundscribe.comments.proposals import ProposalLedger
from groundscribe.projects.models import Project


def decide(
    ledger: ProposalLedger,
    project: Project,
    decisions: Sequence[tuple[str, DecisionKind]],
    now: datetime,
) -> None:
    """Apply ``decisions``, each a proposal id and what is decided about it.

    Raises :class:`~groundscribe.comments.errors.NoSuchProposal` or the
    conflict that names the decision that is not allowed. The caller must not
    commit after a raise: earlier decisions were made in its session.
    """
    for proposal_id, decision in decisions:
        proposal = ledger.get(project, proposal_id)
        match decision:
            case DecisionKind.ACCEPTED:
                if proposal.status is not ProposalStatus.PENDING:
                    raise CannotAccept()
                ledger.accept(proposal, now)
            case DecisionKind.REJECTED:
                if proposal.status not in (ProposalStatus.PENDING, ProposalStatus.STALE):
                    raise CannotReject()
                ledger.reject(proposal, now)
            case DecisionKind.UNDONE:
                if proposal.status is not ProposalStatus.ACCEPTED:
                    raise CannotUndo()
                ledger.undo(proposal, now)
            case DecisionKind.STALE:
                if proposal.status is not ProposalStatus.PENDING:
                    raise CannotMarkStale()
                ledger.mark_stale(proposal, now)


__all__ = ["decide"]
