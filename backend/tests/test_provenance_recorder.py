"""The recorder: operations, invocations, and redaction on the way to storage."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from groundscribe.db import TransactionFactory
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.provenance import models
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType
from groundscribe.provenance.recorder import ProvenanceRecorder, UnknownOperation
from groundscribe.provenance.redaction import Redactor
from groundscribe.provenance.schemas import EffectiveRequest, Message, TokenUsage
from groundscribe.storage.blob_store import BlobStore
from llm_helpers import FIXED_TIME, Harness, build_harness

SECRET = "sk-live-0123456789abcdefghij"


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


def _request(prompt: str = "Summarise the source.") -> EffectiveRequest:
    return EffectiveRequest(
        template_id="summarise",
        template_version="v1",
        rendered_prompt=prompt,
        messages=[Message(role="user", content=prompt)],
        provider_config={"model": "example-model", "api_key": SECRET, "max_tokens": 64},
    )


def test_an_operation_is_opened_running_and_attributed(harness: Harness) -> None:
    with harness.transaction() as session:
        stored = session.get_one(models.Operation, harness.operation.id)

    assert stored.kind == "check_claims"
    assert (stored.user_id, stored.project_id, stored.article_id) == ("u1", "p1", "a1")
    assert stored.status is OperationStatus.RUNNING
    assert stored.started_at == FIXED_TIME
    assert stored.completed_at is None


def test_an_operation_names_the_job_it_ran_for_when_there_was_one(harness: Harness) -> None:
    for_a_job = harness.recorder.start_operation(kind="check_claims", job_id="job-1")
    for_none = harness.recorder.start_operation(kind="check_claims")

    with harness.transaction() as session:
        assert session.get_one(models.Operation, for_a_job.id).job_id == "job-1"
        assert session.get_one(models.Operation, for_none.id).job_id is None
    assert harness.operation.job_id is None


def test_finishing_an_operation_stamps_its_end(harness: Harness) -> None:
    finished = harness.recorder.finish_operation(harness.operation)

    assert finished.status is OperationStatus.SUCCEEDED
    assert finished.completed_at == FIXED_TIME
    assert finished.error is None


def test_failing_an_operation_keeps_a_redacted_reason(harness: Harness) -> None:
    failed = harness.recorder.fail_operation(
        harness.operation, error=f"the endpoint rejected {SECRET}"
    )

    assert failed.status is OperationStatus.FAILED
    assert failed.error is not None and SECRET not in failed.error
    assert "the endpoint rejected" in failed.error


def test_an_operation_that_was_never_started_cannot_be_finished(harness: Harness) -> None:
    ghost = models.Operation(id="ghost", kind="x", started_at=FIXED_TIME)

    with pytest.raises(UnknownOperation):
        harness.recorder.finish_operation(ghost)


def test_an_invocation_stores_request_and_responses_as_separate_snapshots(
    harness: Harness,
) -> None:
    started = datetime(2026, 1, 2, 3, 0, 0, tzinfo=UTC)

    invocation = harness.recorder.record_model_invocation(
        harness.operation,
        request=_request(),
        api_type="openai",
        model="example-model",
        outcome=InvocationOutcome.ACCEPTED,
        raw_response='{"ok": true}',
        parsed_response={"ok": True},
        usage=TokenUsage(input_tokens=5, output_tokens=2),
        model_connection_id="conn-1",
        started_at=started,
    )

    assert invocation.started_at == started
    assert invocation.completed_at == FIXED_TIME
    assert harness.snapshot(invocation.raw_response_snapshot_id) == '{"ok": true}'
    assert harness.snapshot(invocation.parsed_response_snapshot_id) == {"ok": True}
    with harness.transaction() as session:
        request = session.get_one(ArtifactSnapshot, invocation.request_snapshot_id)
        assert request.artifact_type is ArtifactType.EFFECTIVE_REQUEST
        assert request.created_by_operation_id == harness.operation.id


def test_secrets_are_removed_before_anything_is_stored(harness: Harness) -> None:
    invocation = harness.recorder.record_model_invocation(
        harness.operation,
        request=_request(prompt=f"my key is {SECRET}"),
        api_type="openai",
        model="example-model",
        outcome=InvocationOutcome.PROVIDER_ERROR,
        raw_response=f"echo: {SECRET}",
        parsed_response={"echo": SECRET},
        error_message=f"401 for {SECRET}",
    )

    stored = harness.snapshot(invocation.request_snapshot_id)
    assert stored["redacted"] is True
    assert stored["provider_config"]["api_key"] == "[REDACTED:api_key]"
    assert stored["provider_config"]["max_tokens"] == 64
    assert SECRET not in str(stored)
    assert SECRET not in harness.snapshot(invocation.raw_response_snapshot_id)
    assert SECRET not in str(harness.snapshot(invocation.parsed_response_snapshot_id))
    assert invocation.error_message is not None and SECRET not in invocation.error_message


def test_a_registered_literal_secret_is_removed_even_without_a_shape(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = build_harness(transaction, tmp_path, redactor=Redactor(secrets=["plain looking key"]))

    invocation = harness.recorder.record_model_invocation(
        harness.operation,
        request=_request(),
        api_type="openai",
        model="example-model",
        outcome=InvocationOutcome.ACCEPTED,
        raw_response="the server echoed plain looking key back",
    )

    assert harness.snapshot(invocation.raw_response_snapshot_id) == (
        "the server echoed [REDACTED:secret] back"
    )


def test_a_retry_resending_the_same_request_stores_one_blob(harness: Harness) -> None:
    first = harness.recorder.record_model_invocation(
        harness.operation,
        request=_request(),
        api_type="openai",
        model="example-model",
        outcome=InvocationOutcome.TIMEOUT,
    )
    second = harness.recorder.record_model_invocation(
        harness.operation,
        request=_request(),
        api_type="openai",
        model="example-model",
        outcome=InvocationOutcome.ACCEPTED,
        parent=first,
        retry_type=RetryType.NETWORK,
    )

    assert second.attempt_ordinal == 2
    assert second.parent_invocation_id == first.id
    with harness.transaction() as session:
        one = session.get_one(ArtifactSnapshot, first.request_snapshot_id)
        two = session.get_one(ArtifactSnapshot, second.request_snapshot_id)
    assert one.id != two.id
    assert one.content_hash == two.content_hash


def test_a_follow_up_attempt_must_say_why_it_exists(harness: Harness) -> None:
    def record(**kwargs: object) -> models.ModelInvocation:
        return harness.recorder.record_model_invocation(
            harness.operation,
            request=_request(),
            api_type="openai",
            model="example-model",
            outcome=InvocationOutcome.ACCEPTED,
            **kwargs,  # type: ignore[arg-type]
        )

    first = record()
    with pytest.raises(ValueError, match="retry_type"):
        record(parent=first)
    with pytest.raises(ValueError, match="parent"):
        record(retry_type=RetryType.NETWORK)


def test_the_default_clock_and_ids_are_real(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    recorder = ProvenanceRecorder(transaction, BlobStore(tmp_path / "b"))

    first = recorder.start_operation(kind="a")
    second = recorder.start_operation(kind="b")

    assert first.id != second.id
    assert first.started_at.tzinfo is not None
    assert recorder.clock().tzinfo is not None
