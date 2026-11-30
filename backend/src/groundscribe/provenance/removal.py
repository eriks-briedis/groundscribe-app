"""Deleting the traces of model calls, by hand.

Traces are kept until a person deletes them; nothing here runs by itself. What goes is
the operations and the calls beneath them, and the snapshots that hold their requests
and responses. The stored bytes are content-addressed and may be shared with other
rows, so they are left where they are, as they are when a project is deleted, until
``groundscribe storage prune`` collects the ones nothing refers to.

**What refers to an operation is cleared first.** A revision may name the operation
that produced it; it keeps the revision and forgets the name. Nothing else
holds an operation's id as a key, and no snapshot but the ones a call recorded was
written for one.

**An operation that may still be written to is kept.** A connection test records under
its operation for as long as it runs and a job for as long as its handler does, which
goes on past the job's own end, a cancellation or a newer request for the same work. One
whose record had been taken away would fail halfway. So an operation still marked as
running goes only when it is **stale**: it started, and has had no call recorded under
it, for longer than :data:`STALE_AFTER`. That is what a worker that stopped leaves behind;
an operation that ended in any way is deleted like the rest.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import batched

from sqlalchemy import and_, delete, or_, select, update
from sqlalchemy.orm import Session

from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.llm.factory import DEFAULT_TIMEOUT_SECONDS
from groundscribe.llm.protocol import RetryPolicy
from groundscribe.projects.models import Revision
from groundscribe.provenance.enums import OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.provenance.traces import TraceScope

#: How long an operation that is still marked as running may go without a call being recorded
#: before it is taken for abandoned. The longest a writer can be silent is one call that the
#: endpoint takes its whole time to answer, once more after a timeout, and the wait between:
#: the model client's timeout, the retry policy's timeout retries and its longest backoff. A
#: handler that has been cancelled stops at its next check, which is at the latest after that
#: call. A connection test is shorter still: at most ten calls of a minute each.
STALE_AFTER = timedelta(
    seconds=DEFAULT_TIMEOUT_SECONDS * (RetryPolicy().max_timeout_retries + 1)
    + RetryPolicy().max_backoff_seconds
)

#: How many rows one statement names, under every database's parameter limit.
_BATCH = 500


def delete_traces(session: Session, scope: TraceScope, *, now: datetime) -> int:
    """Delete the traces in ``scope`` that are over; how many operations went.

    An operation still marked as running stays unless it is stale at ``now``. Bound to a
    session and never commits.
    """
    cutoff = now - STALE_AFTER
    written_lately = (
        select(ModelInvocation.id)
        .where(ModelInvocation.operation_id == Operation.id, ModelInvocation.completed_at >= cutoff)
        .exists()
    )
    finished = or_(
        Operation.status != OperationStatus.RUNNING,
        and_(Operation.started_at < cutoff, ~written_lately),
    )
    operation_ids = list(session.scalars(select(Operation.id).where(*scope.conditions(), finished)))
    snapshot_ids: set[str] = set()
    for batch in batched(operation_ids, _BATCH):
        rows = session.execute(
            select(
                ModelInvocation.request_snapshot_id,
                ModelInvocation.raw_response_snapshot_id,
                ModelInvocation.parsed_response_snapshot_id,
            ).where(ModelInvocation.operation_id.in_(batch))
        )
        snapshot_ids.update(found for row in rows for found in row if found)
        session.execute(
            update(Revision).where(Revision.operation_id.in_(batch)).values(operation_id=None)
        )
        session.execute(delete(ModelInvocation).where(ModelInvocation.operation_id.in_(batch)))
        session.execute(delete(Operation).where(Operation.id.in_(batch)))
    for batch in batched(snapshot_ids, _BATCH):
        session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))
    return len(operation_ids)


__all__ = ["delete_traces"]
