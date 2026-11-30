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

**An operation that is still being written is kept.** A job that is waiting or running
goes on recording under its operation, and one whose record had been taken away would
fail halfway. An operation still marked as running whose job has ended (or has no job
that is known) is what a stopped worker leaves behind, and is deleted like the rest.
"""

from __future__ import annotations

from itertools import batched

from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.projects.models import Revision
from groundscribe.provenance.enums import OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.provenance.traces import TraceScope

#: How many rows one statement names, under every database's parameter limit.
_BATCH = 500


def delete_traces(session: Session, scope: TraceScope) -> int:
    """Delete the traces in ``scope`` that are finished; how many operations went.

    Bound to a session and never commits.
    """
    working = select(Job.id).where(Job.status.in_((JobStatus.PENDING, JobStatus.RUNNING)))
    finished = or_(
        Operation.status != OperationStatus.RUNNING,
        Operation.job_id.is_(None),
        Operation.job_id.not_in(working),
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
