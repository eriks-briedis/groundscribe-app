"""The repair ladder: feedback, then constrained repair, then giving up — all recorded."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundscribe.db import TransactionFactory
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.generation import (
    GenerationFailed,
    GenerationResult,
    RepairPolicy,
    RepairRung,
)
from groundscribe.llm.protocol import RetryPolicy, TokenUsage
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType
from groundscribe.provenance.models import Operation
from llm_helpers import INVALID_ENUM, TEMPLATE, VALID, Assessment, Harness, build_harness


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


async def _generate(harness: Harness) -> GenerationResult[Assessment]:
    return await harness.generator.generate(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables={"claim": "Latency fell by 40%."},
        schema=Assessment,
    )


async def test_rung_one_resends_the_original_request_with_the_errors_appended(
    harness: Harness,
) -> None:
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    first, second = harness.client.received_requests
    assert second.messages[: len(first.messages)] == first.messages
    assert second.messages[-1].role == "user"
    assert "verdict" in second.messages[-1].content

    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.INVALID_SCHEMA,
        InvocationOutcome.ACCEPTED,
    ]
    assert result.attempts[1].retry_type is RetryType.INVALID_SCHEMA
    assert result.attempts[1].parent_invocation_id == result.attempts[0].id
    assert [call.attempt_ordinal for call in result.attempts] == [1, 2]


async def test_rung_two_replaces_the_framing_with_the_repair_prompt(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_text(TEMPLATE, "still not json")
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    repair = harness.client.received_requests[2]
    assert "Assess this claim" not in repair.user_text()
    assert "still not json" in repair.user_text()
    assert "Assessment" in repair.user_text()
    assert result.attempts[2].retry_type is RetryType.CONTENT_REPAIR
    assert (result.attempts[2].template_id, result.attempts[2].template_version) == (
        "repair",
        "v1",
    )


async def test_an_exhausted_ladder_fails_with_every_attempt_attached(harness: Harness) -> None:
    for _ in range(3):
        harness.client.script_response(TEMPLATE, INVALID_ENUM)

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    failure = raised.value
    assert failure.call_key == TEMPLATE
    assert failure.error_type == "invalid_schema"
    assert "verdict" in failure.reason
    assert len(failure.attempts) == 3
    assert [call.outcome for call in harness.invocations()] == [
        InvocationOutcome.INVALID_SCHEMA
    ] * 3


async def test_the_invalid_answer_survives_beside_its_repair(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    rejected, accepted = harness.invocations()
    assert harness.snapshot(rejected.parsed_response_snapshot_id) == INVALID_ENUM
    assert harness.snapshot(accepted.parsed_response_snapshot_id) == VALID
    assert rejected.error_message is not None and "verdict" in rejected.error_message


async def test_usage_counts_the_failed_attempts_too(harness: Harness) -> None:
    usage = TokenUsage(input_tokens=10, output_tokens=3)
    harness.client.script_response(TEMPLATE, INVALID_ENUM, usage=usage)
    harness.client.script_response(TEMPLATE, VALID, usage=usage)

    result = await _generate(harness)

    assert result.usage == TokenUsage(input_tokens=20, output_tokens=6)


async def test_a_reply_that_is_not_an_object_is_invalid_json(harness: Harness) -> None:
    harness.client.script_text(TEMPLATE, "[1, 2, 3]")
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    assert result.attempts[0].outcome is InvocationOutcome.INVALID_JSON
    assert "not a JSON object" in (result.attempts[0].error_message or "")


async def test_a_truncated_answer_is_never_repaired(harness: Harness) -> None:
    harness.client.script_truncated(TEMPLATE, '{"verdict": "supp')

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.error_type == "truncated"
    assert "ran out of room to answer" in raised.value.reason
    assert "Settings, Model connection" in raised.value.reason
    assert len(harness.client.received_requests) == 1


async def test_an_answer_that_finished_before_the_budget_ran_out_is_kept(
    harness: Harness,
) -> None:
    harness.client.script_truncated(TEMPLATE, '{"verdict": "supported", "reason": "complete"}')

    result = await _generate(harness)

    assert result.value.reason == "complete"


async def test_a_refusal_is_recorded_and_not_retried(harness: Harness) -> None:
    harness.client.script_refusal(TEMPLATE, "I will not assess that.")

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.error_type == "refused"
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.REFUSED
    assert stored.error_message == "I will not assess that."


@pytest.mark.parametrize(
    ("failure", "outcome", "retry_type"),
    [
        (InjectableFailure.TIMEOUT, InvocationOutcome.TIMEOUT, RetryType.NETWORK),
        (InjectableFailure.RATE_LIMIT, InvocationOutcome.RATE_LIMITED, RetryType.RATE_LIMIT),
        (
            InjectableFailure.PROVIDER_ERROR,
            InvocationOutcome.PROVIDER_ERROR,
            RetryType.PROVIDER_ERROR,
        ),
    ],
)
async def test_transport_failures_are_retried_and_typed(
    harness: Harness,
    failure: InjectableFailure,
    outcome: InvocationOutcome,
    retry_type: RetryType,
) -> None:
    harness.client.script_failure(TEMPLATE, failure)
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    assert [call.outcome for call in result.attempts] == [outcome, InvocationOutcome.ACCEPTED]
    assert result.attempts[1].retry_type is retry_type
    assert result.attempts[0].raw_response_snapshot_id is None


async def test_transport_retries_stop_at_the_clients_policy(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    client = FakeLLMClient(retry_policy=RetryPolicy(max_attempts=2))
    harness = build_harness(transaction, tmp_path, client=client)
    for _ in range(2):
        client.script_failure(TEMPLATE, InjectableFailure.TIMEOUT)

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.error_type == "timeout"
    assert len(client.received_requests) == 2


async def test_backoff_doubles_between_transport_retries(
    transaction: TransactionFactory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("groundscribe.llm.generation.asyncio.sleep", record)
    client = FakeLLMClient(retry_policy=RetryPolicy(max_attempts=3, backoff_seconds=2.0))
    harness = build_harness(transaction, tmp_path, client=client)
    client.script_failure(TEMPLATE, InjectableFailure.RATE_LIMIT)
    client.script_failure(TEMPLATE, InjectableFailure.RATE_LIMIT)
    client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    assert waits == [2.0, 4.0]


async def test_a_refused_schema_is_never_resent(harness: Harness) -> None:
    harness.client.script_failure(TEMPLATE, InjectableFailure.SCHEMA_REJECTED)

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.error_type == "provider_error"
    assert "Settings, Model connection" in raised.value.reason
    assert len(harness.client.received_requests) == 1


async def test_the_attempt_ceiling_ends_a_ladder_that_would_go_on(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    policy = RepairPolicy(ladder=(RepairRung.FEEDBACK_RETRY,) * 10, max_total_attempts=2)
    harness = build_harness(transaction, tmp_path, repair_policy=policy)
    for _ in range(2):
        harness.client.script_response(TEMPLATE, INVALID_ENUM)

    with pytest.raises(GenerationFailed):
        await _generate(harness)

    assert len(harness.client.received_requests) == 2


async def test_the_attempt_ceiling_also_bounds_transport_retries(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    client = FakeLLMClient(retry_policy=RetryPolicy(max_attempts=10))
    harness = build_harness(
        transaction, tmp_path, client=client, repair_policy=RepairPolicy(max_total_attempts=2)
    )
    for _ in range(2):
        client.script_failure(TEMPLATE, InjectableFailure.PROVIDER_ERROR)

    with pytest.raises(GenerationFailed):
        await _generate(harness)

    assert len(client.received_requests) == 2


async def test_a_failed_generation_leaves_the_operation_to_its_caller(harness: Harness) -> None:
    harness.client.script_refusal(TEMPLATE, "no")

    with pytest.raises(GenerationFailed):
        await _generate(harness)

    with harness.transaction() as session:
        assert session.get_one(Operation, harness.operation.id).status is OperationStatus.RUNNING
