"""The single path every provenance record is written through.

Why a single path: secrets must be removed *before* anything is persisted, and a
rule applied at N call sites is a rule that will be missed at the N+1th. Every
method here redacts its payloads on the way in, so no caller can write an
unredacted record without bypassing the recorder entirely.

**Each method is its own short transaction.** The recorder is handed a way of
opening one rather than a session, because the thing it records is slow: a
recorder bound to one long-lived session would keep that session's transaction —
and on SQLite the write lock — open across every model call made between two of
its writes. What comes back is a detached row, readable after its transaction
has ended.

The clock and id factory are injected. Provenance assertions are about exact
stored values, and wall-clock timestamps with random ids would make the records
unassertable.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from groundscribe.db import TransactionFactory
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.provenance import models
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType
from groundscribe.provenance.redaction import Redactor
from groundscribe.provenance.schemas import EffectiveRequest, TokenUsage
from groundscribe.storage.blob_store import BlobStorage
from groundscribe.storage.snapshot_store import SnapshotStore

#: A payload as handed to the recorder: structured, or raw provider text.
Payload = str | dict[str, Any]


def _default_clock() -> datetime:
    return datetime.now(UTC)


def _default_id() -> str:
    return uuid.uuid4().hex


class UnknownOperation(Exception):
    """An operation was finished or failed that was never started."""


class ProvenanceRecorder:
    """Writes provenance records, redacting every payload before it is persisted."""

    def __init__(
        self,
        transaction: TransactionFactory,
        blobs: BlobStorage,
        *,
        redactor: Redactor | None = None,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._transaction = transaction
        self._blobs = blobs
        self._redactor = redactor or Redactor()
        self._clock = clock or _default_clock
        self._new_id = id_factory or _default_id

    @property
    def clock(self) -> Callable[[], datetime]:
        """The clock this recorder stamps records with.

        Exposed so a collaborator timing something the recorder will store — the
        start of a model call — reads the same source.
        """
        return self._clock

    # ------------------------------------------------------------------
    # Operations
    # ------------------------------------------------------------------

    def start_operation(
        self,
        *,
        kind: str,
        user_id: str | None = None,
        project_id: str | None = None,
        article_id: str | None = None,
        job_id: str | None = None,
    ) -> models.Operation:
        """Open an operation: the thing every model call made for it hangs from.

        ``article_id`` names the article it worked on, when it worked on one. ``job_id``
        names the background job it is run for, so that the calls of a job can be found
        from the job.
        """
        operation = models.Operation(
            id=self._new_id(),
            kind=kind,
            user_id=user_id,
            project_id=project_id,
            article_id=article_id,
            job_id=job_id,
            status=OperationStatus.RUNNING,
            started_at=self._clock(),
        )
        with self._transaction() as session:
            session.add(operation)
        return operation

    def finish_operation(self, operation: models.Operation) -> models.Operation:
        """Mark an operation succeeded and stamp its end."""
        return self._close(operation, OperationStatus.SUCCEEDED, None)

    def fail_operation(self, operation: models.Operation, *, error: str) -> models.Operation:
        """Mark an operation failed, keeping everything recorded beneath it.

        Deliberately a *write*, never a rollback: the invocations recorded so far
        are the only explanation of the failure.
        """
        return self._close(operation, OperationStatus.FAILED, self._redactor.redact_text(error))

    def _close(
        self, operation: models.Operation, status: OperationStatus, error: str | None
    ) -> models.Operation:
        with self._transaction() as session:
            stored = session.get(models.Operation, operation.id)
            if stored is None:
                raise UnknownOperation(operation.id)
            stored.status = status
            stored.completed_at = self._clock()
            stored.error = error
        return stored

    # ------------------------------------------------------------------
    # Model calls
    # ------------------------------------------------------------------

    def record_model_invocation(
        self,
        operation: models.Operation,
        *,
        request: EffectiveRequest,
        api_type: str,
        model: str,
        outcome: InvocationOutcome,
        raw_response: Payload | None = None,
        parsed_response: Payload | None = None,
        parent: models.ModelInvocation | None = None,
        retry_type: RetryType | None = None,
        usage: TokenUsage | None = None,
        error_message: str | None = None,
        model_connection_id: str | None = None,
        started_at: datetime | None = None,
    ) -> models.ModelInvocation:
        """Record one model call, including the ones that failed.

        ``parent`` and ``retry_type`` travel together and are rejected apart: a
        follow-up attempt that does not say why it exists is a bare count, and a
        first attempt claiming a retry type has nothing to retry.

        The request and the two response forms become separate snapshots, so a
        response that parses but fails validation is preserved rather than
        replaced.

        ``usage`` is recorded per attempt, failed attempts included.
        ``started_at`` is when the call was sent; left out, the call is recorded
        as instantaneous at the time of writing.
        """
        if parent is not None and retry_type is None:
            raise ValueError("a follow-up attempt must state its retry_type")
        if parent is None and retry_type is not None:
            raise ValueError("retry_type requires a parent invocation to retry")

        completed_at = self._clock()
        with self._transaction() as session:
            snapshots = SnapshotStore(session, self._blobs)
            request_snapshot = self._write_request(snapshots, request, operation)
            raw_snapshot = self._write_optional(
                snapshots, ArtifactType.RAW_RESPONSE, raw_response, operation
            )
            parsed_snapshot = self._write_optional(
                snapshots, ArtifactType.PARSED_RESPONSE, parsed_response, operation
            )
            invocation = models.ModelInvocation(
                id=self._new_id(),
                operation_id=operation.id,
                parent_invocation_id=parent.id if parent is not None else None,
                attempt_ordinal=1 if parent is None else parent.attempt_ordinal + 1,
                retry_type=retry_type,
                outcome=outcome,
                api_type=api_type,
                model=model,
                model_connection_id=model_connection_id,
                template_id=request.template_id,
                template_version=request.template_version,
                request_snapshot_id=request_snapshot.id,
                raw_response_snapshot_id=_id_of(raw_snapshot),
                parsed_response_snapshot_id=_id_of(parsed_snapshot),
                input_tokens=usage.input_tokens if usage is not None else 0,
                output_tokens=usage.output_tokens if usage is not None else 0,
                cached_input_tokens=usage.cached_input_tokens if usage is not None else None,
                reasoning_tokens=usage.reasoning_tokens if usage is not None else None,
                started_at=started_at or completed_at,
                completed_at=completed_at,
                error_message=(
                    self._redactor.redact_text(error_message) if error_message is not None else None
                ),
            )
            session.add(invocation)
        return invocation

    # ------------------------------------------------------------------
    # Payload persistence (the redaction chokepoint)
    # ------------------------------------------------------------------

    def _write_request(
        self, snapshots: SnapshotStore, request: EffectiveRequest, operation: models.Operation
    ) -> ArtifactSnapshot:
        """Snapshot the redacted effective request, flagged as redacted."""
        payload = self._redactor.redact_payload(request.model_dump())
        payload["redacted"] = True
        return self._write_snapshot(snapshots, ArtifactType.EFFECTIVE_REQUEST, payload, operation)

    def _write_optional(
        self,
        snapshots: SnapshotStore,
        artifact_type: ArtifactType,
        payload: Payload | None,
        operation: models.Operation,
    ) -> ArtifactSnapshot | None:
        if payload is None:
            return None
        return self._write_snapshot(snapshots, artifact_type, self._redact(payload), operation)

    def _redact(self, payload: Payload) -> Payload:
        """Redact a payload whether it arrived as structured data or raw text."""
        if isinstance(payload, str):
            return self._redactor.redact_text(payload)
        return self._redactor.redact_payload(payload)

    def _write_snapshot(
        self,
        snapshots: SnapshotStore,
        artifact_type: ArtifactType,
        payload: Payload,
        operation: models.Operation,
    ) -> ArtifactSnapshot:
        """Serialise an *already redacted* payload into a content-addressed snapshot.

        Serialisation is canonical (sorted keys, no incidental whitespace) so two
        logically identical payloads hash identically and dedup — which is what
        makes a retry that resends the same request cost one blob, not two.
        """
        content = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return snapshots.write(
            artifact_type=artifact_type,
            content=content,
            created_by_operation_id=operation.id,
        )


def _id_of(snapshot: ArtifactSnapshot | None) -> str | None:
    return snapshot.id if snapshot is not None else None


__all__ = ["Payload", "ProvenanceRecorder", "UnknownOperation"]
