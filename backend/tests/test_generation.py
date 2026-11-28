"""Generation through a model target: structured, prompted, and plain text."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from groundscribe.db import TransactionFactory
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.fake import InjectableFailure
from groundscribe.llm.generation import GenerationFailed, strip_code_fence
from groundscribe.llm.protocol import TokenUsage
from groundscribe.prompts import PromptTemplateError
from groundscribe.provenance.enums import InvocationOutcome, RetryType
from llm_helpers import (
    FIXED_TIME,
    INVALID_ENUM,
    TEMPLATE,
    VALID,
    Assessment,
    Harness,
    build_harness,
)

VARIABLES = {"claim": "Latency fell by 40%."}


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


async def _generate(harness: Harness, **target: object) -> object:
    return await harness.generator.generate(
        harness.operation,
        harness.target(**target),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
    )


# ---------------------------------------------------------------- the target


async def test_the_target_decides_where_and_how_the_call_goes(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(
        harness,
        api_type="openai",
        model="example-model",
        max_output_tokens=512,
        temperature=0.1,
        timeout_seconds=30.0,
        connection_id="conn-1",
    )

    sent = harness.client.last_request
    assert sent is not None and sent.runtime is not None
    assert sent.runtime.provider == "openai"
    assert sent.runtime.model == "example-model"
    assert sent.runtime.max_output_tokens == 512
    assert sent.runtime.temperature == 0.1
    assert sent.runtime.timeout_seconds == 30.0
    assert sent.runtime.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA
    assert sent.runtime.client_version == "fake-client-1"
    assert sent.schema_name == "Assessment"
    assert sent.output_schema == Assessment.model_json_schema()

    (stored,) = harness.invocations()
    assert (stored.api_type, stored.model) == ("openai", "example-model")
    assert stored.model_connection_id == "conn-1"
    assert stored.operation_id == harness.operation.id


async def test_a_valid_answer_is_returned_validated_and_recorded(harness: Harness) -> None:
    harness.client.script_response(
        TEMPLATE,
        VALID,
        usage=TokenUsage(
            input_tokens=20, output_tokens=6, cached_input_tokens=5, reasoning_tokens=1
        ),
    )

    result = await harness.generator.generate(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
    )

    assert result.value == Assessment.model_validate(VALID)
    assert result.usage == TokenUsage(input_tokens=20, output_tokens=6)
    assert result.attempts == (result.invocation,)

    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.ACCEPTED
    assert stored.attempt_ordinal == 1
    assert stored.retry_type is None
    assert (stored.template_id, stored.template_version) == (TEMPLATE, "v1")
    assert (stored.input_tokens, stored.output_tokens) == (20, 6)
    assert (stored.cached_input_tokens, stored.reasoning_tokens) == (5, 1)
    assert stored.started_at == stored.completed_at == FIXED_TIME
    assert harness.snapshot(stored.parsed_response_snapshot_id) == VALID

    request = harness.snapshot(stored.request_snapshot_id)
    assert request["redacted"] is True
    assert request["template_variables"] == VARIABLES
    assert [m["role"] for m in request["messages"]] == ["system", "user"]


async def test_recording_runs_off_the_event_loop_thread_and_keeps_its_order(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[int] = []
    record = harness.recorder.record_model_invocation

    def note_thread(*args: object, **kwargs: object) -> object:
        threads.append(threading.get_ident())
        return record(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(harness.recorder, "record_model_invocation", note_thread)
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    assert len(threads) == 2
    assert threading.get_ident() not in threads
    assert [row.attempt_ordinal for row in harness.invocations()] == [1, 2]


async def test_the_body_is_sent_once_as_messages(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    sent = harness.client.last_request
    assert sent is not None
    assert sent.prompt == ""
    assert sent.user_text() == "Assess this claim: Latency fell by 40%."


async def test_the_call_key_defaults_to_the_template_and_can_be_named(harness: Harness) -> None:
    harness.client.script_response("check:claim-7", VALID)

    result = await harness.generator.generate(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
        call_key="check:claim-7",
    )

    assert result.value.reason == "the source says so"


async def test_an_unknown_template_fails_before_any_call(harness: Harness) -> None:
    with pytest.raises(PromptTemplateError):
        await harness.generator.generate(
            harness.operation,
            harness.target(),
            template_id="nosuch",
            variables={},
            schema=Assessment,
        )

    assert harness.client.received_requests == ()


# ---------------------------------------------------------------- prompted mode


async def test_prompted_mode_spells_the_schema_out_in_the_prompt(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness, structured_output_mode=StructuredOutputMode.PROMPTED)

    sent = harness.client.last_request
    assert sent is not None and sent.runtime is not None
    assert sent.runtime.structured_output_mode is StructuredOutputMode.PROMPTED
    assert [m.role for m in sent.messages] == ["system", "user"]
    body = sent.user_text()
    assert body.startswith("Assess this claim: Latency fell by 40%.")
    assert "JSON schema:" in body
    assert '"verdict"' in body and '"unsupported"' in body

    (stored,) = harness.invocations()
    assert harness.snapshot(stored.request_snapshot_id)["rendered_prompt"] == body


async def test_other_modes_leave_the_prompt_alone(harness: Harness) -> None:
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness, structured_output_mode=StructuredOutputMode.JSON_MODE)

    sent = harness.client.last_request
    assert sent is not None
    assert sent.user_text() == "Assess this claim: Latency fell by 40%."


async def test_a_fenced_reply_is_parsed_and_validated(harness: Harness) -> None:
    harness.client.script_text(
        TEMPLATE, '```json\n{"verdict": "unsupported", "reason": "no figure in the source"}\n```'
    )

    result = await harness.generator.generate(
        harness.operation,
        harness.target(structured_output_mode=StructuredOutputMode.PROMPTED),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
    )

    assert result.value.verdict == "unsupported"
    (stored,) = harness.invocations()
    assert harness.snapshot(stored.raw_response_snapshot_id).startswith("```json")


async def test_a_prompted_reply_that_is_wrong_climbs_the_same_ladder(harness: Harness) -> None:
    harness.client.script_text(TEMPLATE, "Sure! Here is the answer you asked for.")
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_text(TEMPLATE, '```\n{"verdict": "supported", "reason": "ok"}\n```')

    result = await harness.generator.generate(
        harness.operation,
        harness.target(structured_output_mode=StructuredOutputMode.PROMPTED),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
    )

    assert result.value.reason == "ok"
    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.INVALID_JSON,
        InvocationOutcome.INVALID_SCHEMA,
        InvocationOutcome.ACCEPTED,
    ]
    assert [call.retry_type for call in result.attempts] == [
        None,
        RetryType.INVALID_SCHEMA,
        RetryType.CONTENT_REPAIR,
    ]
    feedback = harness.client.received_requests[1]
    assert [m.role for m in feedback.messages] == ["system", "user", "assistant", "user"]
    assert "JSON schema:" in feedback.messages[1].content


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ('{"a": 1}', '{"a": 1}'),
        ('  {"a": 1}\n', '{"a": 1}'),
        ('```json\n{"a": 1}\n```', '{"a": 1}'),
        ('```\n{"a": 1}\n```\n', '{"a": 1}'),
        ('```JSON  \r\n{"a": 1}\r\n```', '{"a": 1}'),
        ("```json\n```", ""),
        ('text before ```json\n{"a": 1}\n```', 'text before ```json\n{"a": 1}\n```'),
    ],
)
def test_strip_code_fence(raw: str, expected: str) -> None:
    assert strip_code_fence(raw) == expected


# ---------------------------------------------------------------- plain text


async def test_generate_text_returns_prose_and_records_the_call(harness: Harness) -> None:
    harness.client.script_text(
        TEMPLATE, "A paragraph of prose.", usage=TokenUsage(input_tokens=8, output_tokens=4)
    )

    result = await harness.generator.generate_text(
        harness.operation,
        harness.target(structured_output_mode=StructuredOutputMode.PROMPTED, connection_id="c1"),
        template_id=TEMPLATE,
        variables=VARIABLES,
    )

    assert result.text == "A paragraph of prose."
    assert result.usage == TokenUsage(input_tokens=8, output_tokens=4)

    sent = harness.client.last_request
    assert sent is not None and sent.runtime is not None
    assert sent.runtime.structured_output_mode is StructuredOutputMode.NONE
    assert sent.output_schema is None
    assert "JSON schema" not in sent.user_text()

    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.ACCEPTED
    assert stored.model_connection_id == "c1"
    assert stored.parsed_response_snapshot_id is None
    assert harness.snapshot(stored.raw_response_snapshot_id) == "A paragraph of prose."
    assert harness.snapshot(stored.request_snapshot_id)["output_schema"] is None


async def test_generate_text_retries_transport_failures(harness: Harness) -> None:
    harness.client.script_failure("draft", InjectableFailure.RATE_LIMIT)
    harness.client.script_text("draft", "Second time lucky.")

    result = await harness.generator.generate_text(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=VARIABLES,
        call_key="draft",
    )

    assert result.text == "Second time lucky."
    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.RATE_LIMITED,
        InvocationOutcome.ACCEPTED,
    ]
    assert result.attempts[1].retry_type is RetryType.RATE_LIMIT
    assert result.attempts[1].parent_invocation_id == result.attempts[0].id


async def test_generate_text_refuses_to_return_a_cut_off_answer(harness: Harness) -> None:
    harness.client.script_truncated(TEMPLATE, "A paragraph that stops mid")

    with pytest.raises(GenerationFailed) as raised:
        await harness.generator.generate_text(
            harness.operation, harness.target(), template_id=TEMPLATE, variables=VARIABLES
        )

    assert raised.value.error_type == "truncated"
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.TRUNCATED
    assert harness.snapshot(stored.raw_response_snapshot_id) == "A paragraph that stops mid"


async def test_generate_text_stops_on_a_refusal(harness: Harness) -> None:
    harness.client.script_refusal(TEMPLATE, "I cannot write that.")

    with pytest.raises(GenerationFailed, match="I cannot write that"):
        await harness.generator.generate_text(
            harness.operation, harness.target(), template_id=TEMPLATE, variables=VARIABLES
        )

    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.REFUSED
