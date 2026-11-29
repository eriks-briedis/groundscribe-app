"""Streaming a text generation: pieces as they arrive, and the same record as a plain call."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from groundscribe.db import TransactionFactory
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidRequestError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.generation import GenerationCancelled, GenerationFailed, TextResult
from groundscribe.llm.protocol import StreamChunk, TokenUsage
from groundscribe.provenance.enums import InvocationOutcome, RetryType
from llm_helpers import TEMPLATE, Harness, build_harness
from streaming_helpers import StreamingClient

VARIABLES = {"claim": "Latency fell by 40%."}


@pytest.fixture
def client() -> StreamingClient:
    return StreamingClient()


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path, client: StreamingClient) -> Harness:
    return build_harness(transaction, tmp_path, client=client)


async def _text(
    harness: Harness,
    pieces: list[str] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> TextResult:
    taken = pieces if pieces is not None else []
    return await harness.generator.generate_text(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=VARIABLES,
        on_text=taken.append,
        cancelled=cancelled,
    )


async def test_text_is_passed_on_in_the_pieces_it_arrives_in(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(
        TEMPLATE,
        "A para",
        "graph of ",
        "prose.",
        usage=TokenUsage(input_tokens=8, output_tokens=4),
        stop_reason="stop",
    )
    pieces: list[str] = []

    result = await _text(harness, pieces)

    assert pieces == ["A para", "graph of ", "prose."]
    assert result.text == "A paragraph of prose."
    assert result.usage == TokenUsage(input_tokens=8, output_tokens=4)
    assert len(client.streams) == 1
    assert client.received_requests == ()


async def test_a_streamed_call_is_recorded_as_a_plain_call_is(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, "A para", "graph.", usage=TokenUsage(input_tokens=8))
    client.script_text(TEMPLATE, "A paragraph.", usage=TokenUsage(input_tokens=8))
    streamed = await _text(harness)
    plain = await harness.generator.generate_text(
        harness.operation, harness.target(), template_id=TEMPLATE, variables=VARIABLES
    )

    first, second = harness.invocations()

    assert streamed.text == plain.text
    assert (first.outcome, first.input_tokens, first.template_id) == (
        second.outcome,
        second.input_tokens,
        second.template_id,
    )
    assert first.outcome is InvocationOutcome.ACCEPTED
    assert harness.snapshot(first.raw_response_snapshot_id) == "A paragraph."
    assert harness.snapshot(first.request_snapshot_id) == harness.snapshot(
        second.request_snapshot_id
    )
    assert first.completed_at is not None
    assert first.started_at <= first.completed_at


async def test_the_fake_streams_what_was_scripted_for_a_plain_call(harness: Harness) -> None:
    plain = FakeLLMClient()
    plain.script_text(TEMPLATE, "All at once.", usage=TokenUsage(output_tokens=3))
    other = build_harness_for(harness, plain)
    pieces: list[str] = []

    result = await _text(other, pieces)

    assert (pieces, result.text, result.usage.output_tokens) == (
        ["All at once."],
        "All at once.",
        3,
    )


def build_harness_for(harness: Harness, client: FakeLLMClient) -> Harness:
    """The same generator and records, calling another client."""
    return Harness(
        client=client,
        generator=harness.generator,
        recorder=harness.recorder,
        transaction=harness.transaction,
        blobs=harness.blobs,
        operation=harness.operation,
    )


async def test_a_cut_off_streamed_answer_is_a_failure_and_is_recorded_with_its_text(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, "A paragraph that stops ", "mid", stop_reason="length")
    pieces: list[str] = []

    with pytest.raises(GenerationFailed) as raised:
        await _text(harness, pieces)

    assert raised.value.error_type == "truncated"
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.TRUNCATED
    assert harness.snapshot(stored.raw_response_snapshot_id) == "A paragraph that stops mid"


async def test_a_refusal_in_a_stream_is_a_failure(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, refusal="I cannot write that.")

    with pytest.raises(GenerationFailed, match="I cannot write that"):
        await _text(harness)

    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.REFUSED


async def test_a_stream_with_no_text_is_a_failure(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, "  ", "\n")
    pieces: list[str] = []

    with pytest.raises(GenerationFailed, match="empty answer"):
        await _text(harness, pieces)

    assert (harness.invocations()[0].outcome, pieces) == (
        InvocationOutcome.PROVIDER_ERROR,
        ["  ", "\n"],
    )


async def test_a_stream_that_fails_before_any_text_is_tried_again_as_a_failed_send_is(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, fail_with=LLMRateLimitError("slow down"))
    client.script_stream(TEMPLATE, "Second ", "time.")
    pieces: list[str] = []

    result = await _text(harness, pieces)

    assert (pieces, result.text) == (["Second ", "time."], "Second time.")
    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.RATE_LIMITED,
        InvocationOutcome.ACCEPTED,
    ]
    assert result.attempts[1].retry_type is RetryType.RATE_LIMIT


async def test_a_stream_the_endpoint_refuses_is_asked_for_once_without_streaming(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, fail_with=LLMInvalidRequestError("stream is not supported"))
    client.script_text(TEMPLATE, "The whole text.", usage=TokenUsage(output_tokens=3))
    pieces: list[str] = []

    result = await _text(harness, pieces)

    assert (pieces, result.text) == (["The whole text."], "The whole text.")
    refused, accepted = result.attempts
    assert (refused.outcome, accepted.outcome) == (
        InvocationOutcome.PROVIDER_ERROR,
        InvocationOutcome.ACCEPTED,
    )
    assert accepted.retry_type is RetryType.PROVIDER_ERROR
    assert accepted.parent_invocation_id == refused.id
    assert len(client.received_requests) == 1


async def test_a_refusal_of_the_plain_request_too_is_a_failure_and_nothing_more_is_sent(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, fail_with=LLMInvalidRequestError("refused"))
    client.script_failure(TEMPLATE, InjectableFailure.SCHEMA_REJECTED)
    pieces: list[str] = []

    with pytest.raises(GenerationFailed):
        await _text(harness, pieces)

    assert pieces == []
    assert len(client.received_requests) == 1
    assert [call.outcome for call in harness.invocations()] == [
        InvocationOutcome.PROVIDER_ERROR
    ] * 2


@pytest.mark.parametrize(
    "refusal",
    [
        LLMAuthenticationError("the key was rejected"),
        LLMNotFoundError("nothing at this address"),
    ],
)
async def test_a_refusal_the_plain_request_would_meet_too_is_not_asked_again(
    harness: Harness, client: StreamingClient, refusal: LLMInvalidRequestError
) -> None:
    client.script_stream(TEMPLATE, fail_with=refusal)

    with pytest.raises(GenerationFailed, match=str(refusal)):
        await _text(harness)

    assert client.received_requests == ()
    assert len(harness.invocations()) == 1


@pytest.mark.parametrize(
    "failure", [LLMTimeoutError("no answer"), LLMProviderError("overloaded", status_code=503)]
)
async def test_a_stream_that_fails_after_text_came_is_a_failure_and_is_not_restarted(
    harness: Harness, client: StreamingClient, failure: LLMError
) -> None:
    client.script_stream(TEMPLATE, "Half of ", "a sentence", fail_with=failure)
    client.script_stream(TEMPLATE, "A restart that must not happen.")
    pieces: list[str] = []

    with pytest.raises(GenerationFailed, match="after 18 characters had arrived") as raised:
        await _text(harness, pieces)

    assert pieces == ["Half of ", "a sentence"]
    assert len(client.streams) == 1
    assert raised.value.__cause__ is not None
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.PROVIDER_ERROR


async def test_a_cancelled_stream_is_closed_and_recorded_with_the_text_that_came(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, "One ", "two ", "three ", "four")
    pieces: list[str] = []
    asked: list[int] = []

    def cancelled() -> bool:
        asked.append(len(pieces))
        return len(pieces) == 2

    with pytest.raises(GenerationCancelled) as raised:
        await _text(harness, pieces, cancelled=cancelled)

    assert raised.value.text == "One two "
    assert pieces == ["One ", "two "]
    assert asked == [0, 1, 2]
    assert client.closed_early
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.CANCELLED
    assert harness.snapshot(stored.raw_response_snapshot_id) == "One two "


async def test_cancelled_is_not_asked_when_nothing_is_streamed(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_text(TEMPLATE, "Plain.")

    def never() -> bool:
        raise AssertionError("asked")

    result = await harness.generator.generate_text(
        harness.operation,
        harness.target(),
        template_id=TEMPLATE,
        variables=VARIABLES,
        cancelled=never,
    )

    assert result.text == "Plain."
    assert client.streams == []


async def test_a_refusal_of_the_plain_request_after_a_refused_stream_passes_no_text_on(
    harness: Harness, client: StreamingClient
) -> None:
    client.script_stream(TEMPLATE, fail_with=LLMInvalidRequestError("stream is not supported"))
    client.script_refusal(TEMPLATE, "I cannot write that.")
    pieces: list[str] = []

    with pytest.raises(GenerationFailed, match="I cannot write that"):
        await _text(harness, pieces)

    assert pieces == []
    assert [call.outcome for call in harness.invocations()] == [
        InvocationOutcome.PROVIDER_ERROR,
        InvocationOutcome.REFUSED,
    ]


class _Pieces:
    """An async iterator that is not a generator, so it cannot be closed."""

    def __init__(self, *texts: str) -> None:
        self._texts = list(texts)

    def __aiter__(self) -> _Pieces:
        return self

    async def __anext__(self) -> StreamChunk:
        if not self._texts:
            raise StopAsyncIteration
        return StreamChunk(text=self._texts.pop(0))


async def test_a_stream_that_is_any_async_iterator_is_read_to_its_end(
    harness: Harness, client: StreamingClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(client, "stream", lambda request: _Pieces("Plain ", "iterator."))
    pieces: list[str] = []

    result = await _text(harness, pieces)

    assert (pieces, result.text) == (["Plain ", "iterator."], "Plain iterator.")
