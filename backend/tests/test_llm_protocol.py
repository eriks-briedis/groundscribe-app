"""The request and response shapes every client shares."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from groundscribe.llm.adapters import AnthropicClient, OllamaClient, OpenAIClient
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.protocol import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    RetryPolicy,
    RuntimeConfig,
    request_timeout,
)
from groundscribe.provenance.schemas import Message


@pytest.mark.parametrize(
    "client",
    [
        FakeLLMClient(),
        OpenAIClient(model="example-model", base_url="https://api.example.com/v1"),
        OllamaClient(model="example-model", base_url="http://localhost:11434"),
        AnthropicClient(model="example-model", base_url="https://api.example.com"),
    ],
)
def test_every_client_satisfies_the_protocol(client: object) -> None:
    assert isinstance(client, LLMClient)


def test_requests_are_frozen() -> None:
    request = LLMRequest(call_key="call", prompt="hello")
    with pytest.raises(ValidationError):
        request.prompt = "changed"  # type: ignore[misc]


def test_user_text_reads_the_last_user_message_or_the_prompt() -> None:
    conversation = LLMRequest(
        call_key="call",
        messages=(
            Message(role="system", content="be terse"),
            Message(role="user", content="first"),
            Message(role="user", content="second"),
        ),
    )
    assert conversation.user_text() == "second"
    assert LLMRequest(call_key="call", prompt="plain").user_text() == "plain"


def test_raw_text_prefers_emitted_text_then_structured_output() -> None:
    assert LLMResponse(text="as emitted", output={"a": 1}).raw_text == "as emitted"
    assert LLMResponse(output={"b": 2, "a": 1}).raw_text == '{"a":1,"b":2}'
    assert LLMResponse().raw_text == ""


def test_only_a_length_stop_counts_as_truncated() -> None:
    assert LLMResponse(stop_reason="length").truncated is True
    assert LLMResponse(stop_reason="stop").truncated is False
    assert LLMResponse().truncated is False


def test_the_runtime_config_serialises_to_plain_json() -> None:
    config = RuntimeConfig(
        provider="openai",
        model="example-model",
        structured_output_mode=StructuredOutputMode.PROMPTED,
        stop_sequences=("END",),
    )

    stored = config.as_provider_config()

    assert stored["structured_output_mode"] == "prompted"
    assert stored["stop_sequences"] == ["END"]
    assert stored["retry_policy"] == {
        "version": "2",
        "max_attempts": 3,
        "backoff_seconds": 1.0,
        "max_backoff_seconds": 30.0,
        "max_timeout_retries": 1,
    }


@pytest.mark.parametrize(
    ("attempt", "retry_after", "wait"),
    [
        (1, None, 1.0),
        (2, None, 2.0),
        (3, None, 4.0),
        (10, None, 30.0),
        (1, 12.0, 12.0),
        (3, 2.0, 4.0),
        (1, 3600.0, 30.0),
    ],
)
def test_the_wait_doubles_honours_retry_after_and_is_capped(
    attempt: int, retry_after: float | None, wait: float
) -> None:
    assert RetryPolicy().wait_seconds(attempt, retry_after=retry_after) == wait


def test_a_retry_policy_needs_at_least_one_attempt() -> None:
    with pytest.raises(ValidationError):
        RetryPolicy(max_attempts=0)


def test_the_request_timeout_wins_over_the_client_default() -> None:
    bare = LLMRequest(call_key="call")
    timed = LLMRequest(
        call_key="call",
        runtime=RuntimeConfig(provider="openai", model="example-model", timeout_seconds=5.0),
    )
    untimed = LLMRequest(
        call_key="call", runtime=RuntimeConfig(provider="openai", model="example-model")
    )

    assert request_timeout(bare, 600.0) == 600.0
    assert request_timeout(timed, 600.0) == 5.0
    assert request_timeout(untimed, 600.0) == 600.0
