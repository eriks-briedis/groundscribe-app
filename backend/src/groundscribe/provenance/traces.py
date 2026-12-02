"""Reading the traces of model calls: what was sent, what came back, and what it cost.

A trace is an :class:`~groundscribe.provenance.models.Operation` with the
:class:`~groundscribe.provenance.models.ModelInvocation` rows beneath it. This is the
one place they are read for a person: the routes of a project and the routes of the
settings differ only in the :class:`TraceScope` they build, so what a person may see
is decided once, here.

**A person sees their own and nothing else.** Every query is bound to the scope's
user, so an operation that belongs to somebody else, or to nobody, is not found, as
one that does not exist is. A scope may also name a project.

**A page of the list costs the same however long it is.** The operations of a page are
read in one query and their calls counted and summed in a second, in the database,
rather than loaded and added up here.

**What was stored is what is returned.** A request or a response was redacted before it
was written (see :mod:`groundscribe.provenance.recorder`); reading it back adds
nothing and removes nothing, except that one larger than :data:`MAX_PAYLOAD_BYTES` is
cut, and says so.
"""

from __future__ import annotations

import base64
import binascii
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, case, func, or_, select
from sqlalchemy.orm import Session

from groundscribe.connections.models import ModelConnection
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.provenance.enums import InvocationOutcome
from groundscribe.provenance.errors import (
    InvalidArticleFilter,
    InvalidCursor,
    InvalidJobFilter,
    NoSuchCall,
    NoSuchOperation,
)
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.storage.blob_store import BlobStorage
from groundscribe.storage.snapshot_store import SnapshotStore

#: What no identifier holds and no database stores in text: PostgreSQL refuses it as a value, so an
#: identifier with one in it is answered as the one that names nothing, before any query.
NUL = "\x00"

#: The most of one request or response that is returned. A longer one is cut here and
#: marked, so that a trace of an enormous article stays readable instead of failing.
MAX_PAYLOAD_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class TraceScope:
    """Whose traces are read, and whether only those of one project.

    Without a ``project_id`` the scope is all of the user's, including the operations
    that belong to no project.
    """

    user_id: str
    project_id: str | None = None

    def conditions(self) -> list[ColumnElement[bool]]:
        """What an operation must satisfy to be in this scope."""
        found = [Operation.user_id == self.user_id]
        if self.project_id is not None:
            found.append(Operation.project_id == self.project_id)
        return found


@dataclass(frozen=True)
class OperationSummary:
    """One operation and what its calls add up to."""

    operation: Operation
    call_count: int
    failed_call_count: int
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class Page:
    """Operations, newest first, and the place to ask for the ones after them."""

    operations: list[OperationSummary]
    next: str | None


@dataclass(frozen=True)
class Call:
    """One model call, and the name of the connection it went through, if that still exists."""

    invocation: ModelInvocation
    connection_name: str | None


@dataclass(frozen=True)
class Payload:
    """One stored request or response, as JSON, and whether it was cut to fit."""

    value: Any
    truncated: bool


@dataclass(frozen=True)
class Payloads:
    """What a call sent and what came back; ``None`` for what was not recorded."""

    request: Payload | None
    raw_response: Payload | None
    parsed_response: Payload | None


class Traces:
    """The traces in one scope, read through a session and the blob store."""

    def __init__(self, session: Session, blobs: BlobStorage, scope: TraceScope) -> None:
        self._session = session
        self._blobs = blobs
        self._scope = scope

    def page(
        self, *, before: str | None, limit: int, job_id: str | None, article_id: str | None
    ) -> Page:
        """Up to ``limit`` operations after the place ``before`` names, newest first.

        ``job_id`` keeps only the operations that ran for that job, and ``article_id`` only
        those that worked on that article. Raises
        :class:`~groundscribe.provenance.errors.InvalidCursor` for a ``before`` that no
        page ended at.
        """
        statement = select(Operation).where(*self._scope.conditions())
        if job_id is not None:
            if NUL in job_id:
                raise InvalidJobFilter()
            statement = statement.where(Operation.job_id == job_id)
        if article_id is not None:
            if NUL in article_id:
                raise InvalidArticleFilter()
            statement = statement.where(Operation.article_id == article_id)
        if before is not None:
            started_at, last_id = _place(before)
            statement = statement.where(
                or_(
                    Operation.started_at < started_at,
                    and_(Operation.started_at == started_at, Operation.id < last_id),
                )
            )
        # One more than asked for: whether it exists is whether there is a next page.
        newest_first = statement.order_by(Operation.started_at.desc(), Operation.id.desc())
        found = list(self._session.scalars(newest_first.limit(limit + 1)))
        shown = found[:limit]
        return Page(
            operations=self._summaries(shown),
            next=_cursor(shown[-1]) if len(found) > limit else None,
        )

    def operation(self, operation_id: str) -> OperationSummary:
        """One operation of the scope; not found when it is not in it."""
        found = None
        if NUL not in operation_id:
            found = self._session.scalars(
                select(Operation).where(Operation.id == operation_id, *self._scope.conditions())
            ).one_or_none()
        if found is None:
            raise NoSuchOperation()
        return self._summaries([found])[0]

    def calls(self, operation: Operation) -> list[Call]:
        """The calls of an operation in the order they were made, a retry after what it retries."""
        return self._calls(operation, ModelInvocation.operation_id == operation.id)

    def call(self, operation: Operation, call_id: str) -> Call:
        """One call of an operation; not found when the operation has no such call."""
        found = (
            []
            if NUL in call_id
            else self._calls(
                operation,
                ModelInvocation.operation_id == operation.id,
                ModelInvocation.id == call_id,
            )
        )
        if not found:
            raise NoSuchCall()
        return found[0]

    def payloads(self, invocation: ModelInvocation) -> Payloads:
        """The request and the two forms of the response a call recorded."""
        references = (
            invocation.request_snapshot_id,
            invocation.raw_response_snapshot_id,
            invocation.parsed_response_snapshot_id,
        )
        snapshots: dict[str | None, ArtifactSnapshot] = {
            snapshot.id: snapshot
            for snapshot in self._session.scalars(
                select(ArtifactSnapshot).where(
                    ArtifactSnapshot.id.in_([found for found in references if found])
                )
            )
        }
        store = SnapshotStore(self._session, self._blobs)
        return Payloads(*(_payload(store, snapshots.get(found)) for found in references))

    def _summaries(self, operations: list[Operation]) -> list[OperationSummary]:
        if not operations:
            return []
        failed = case((ModelInvocation.outcome != InvocationOutcome.ACCEPTED, 1), else_=0)
        sums = self._session.execute(
            select(
                ModelInvocation.operation_id,
                func.count(),
                func.sum(failed),
                func.sum(ModelInvocation.input_tokens),
                func.sum(ModelInvocation.output_tokens),
            )
            .where(ModelInvocation.operation_id.in_([found.id for found in operations]))
            .group_by(ModelInvocation.operation_id)
        )
        totals = {row[0]: tuple(int(figure) for figure in row[1:]) for row in sums}
        return [
            OperationSummary(found, *totals.get(found.id, (0, 0, 0, 0))) for found in operations
        ]

    def _calls(self, operation: Operation, *conditions: ColumnElement[bool]) -> list[Call]:
        rows = self._session.execute(
            select(ModelInvocation, ModelConnection.name)
            .outerjoin(
                ModelConnection,
                and_(
                    ModelConnection.id == ModelInvocation.model_connection_id,
                    ModelConnection.user_id == operation.user_id,
                ),
            )
            .where(*conditions)
            .order_by(
                ModelInvocation.started_at, ModelInvocation.attempt_ordinal, ModelInvocation.id
            )
        )
        return [Call(invocation, name) for invocation, name in rows]


def _cursor(last: Operation) -> str:
    """The place in the list just after ``last``, as text a client hands back unread."""
    text = f"{last.started_at.isoformat()}|{last.id}"
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def _place(cursor: str) -> tuple[datetime, str]:
    """The start time and id a cursor names."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        stamp, _, operation_id = base64.urlsafe_b64decode(padded).decode().partition("|")
        parsed = datetime.fromisoformat(stamp)
        if parsed.tzinfo is None or not operation_id or NUL in operation_id:
            raise InvalidCursor()
        # Here, where an instant at the edge of the calendar can still be refused, and not
        # later when it is bound to a query.
        started_at = parsed.astimezone(UTC)
    except (ValueError, OverflowError, binascii.Error):
        raise InvalidCursor() from None
    return started_at, operation_id


def _payload(store: SnapshotStore, snapshot: ArtifactSnapshot | None) -> Payload | None:
    """The stored JSON of a snapshot, or ``None`` when there is none or its bytes are gone."""
    if snapshot is None:
        return None
    try:
        return _cut(store.read(snapshot))
    except KeyError:
        return None


def _cut(content: bytes) -> Payload:
    """What was stored, parsed; or its first :data:`MAX_PAYLOAD_BYTES` as text when it is longer.

    A stored response that is text is a JSON string, and is cut as the text it holds. A
    longer object or list cannot be cut and still be one, so it is returned as the
    first part of its JSON text.
    """
    if len(content) <= MAX_PAYLOAD_BYTES:
        return Payload(json.loads(content), truncated=False)
    text = json.loads(content) if content.startswith(b'"') else content.decode(errors="replace")
    encoded = text.encode()
    if len(encoded) <= MAX_PAYLOAD_BYTES:
        return Payload(text, truncated=False)
    return Payload(encoded[:MAX_PAYLOAD_BYTES].decode(errors="ignore"), truncated=True)


__all__ = [
    "MAX_PAYLOAD_BYTES",
    "NUL",
    "Call",
    "OperationSummary",
    "Page",
    "Payload",
    "Payloads",
    "TraceScope",
    "Traces",
]
