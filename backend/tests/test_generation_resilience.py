"""What generation does when a provider fails, stalls, or answers with rubbish."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from typing import Any

import httpx
import pytest

from groundscribe.db import TransactionFactory
from groundscribe.llm.adapters import AnthropicClient, OllamaClient, OpenAIClient
from groundscribe.llm.endpoint import (
    REDACTED_KEY,
    EndpointValidationError,
    safe_detail,
    scrub,
    transport_failure,
    validate_api_key,
    without_userinfo,
)
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMContextOverflow,
    LLMError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.generation import GenerationFailed, StructuredGenerator
from groundscribe.llm.protocol import LLMRequest, LLMResponse, RetryPolicy, RuntimeConfig
from groundscribe.provenance.enums import InvocationOutcome
from groundscribe.provenance.schemas import Message
from llm_helpers import INVALID_ENUM, TEMPLATE, VALID, Assessment, Harness, build_harness

VARIABLES = {"claim": "Latency fell by 40%."}
KEY = "sk-test-0123456789abcdef"


class FailingClient(FakeLLMClient):
    """A fake that raises the given errors, in order, before its script runs."""

    def __init__(self, *failures: LLMError, retry_policy: RetryPolicy | None = None) -> None:
        super().__init__(retry_policy=retry_policy)
        self._failures = deque(failures)
        self.calls = 0

    async def complete(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self._failures:
            raise self._failures.popleft()
        return await super().complete(request)


class Waits:
    """Stands in for sleeping: records each wait and returns at once."""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


def _harness(
    transaction: TransactionFactory, tmp_path: Path, client: FakeLLMClient, waits: Waits
) -> Harness:
    harness = build_harness(transaction, tmp_path, client=client)
    harness.generator = StructuredGenerator(
        recorder=harness.recorder, prompts=harness.generator._prompts, sleep=waits
    )
    return harness


async def _generate(harness: Harness, **target: Any) -> Any:
    return await harness.generator.generate(
        harness.operation,
        harness.target(**target),
        template_id=TEMPLATE,
        variables=VARIABLES,
        schema=Assessment,
    )


async def _text(harness: Harness) -> Any:
    return await harness.generator.generate_text(
        harness.operation, harness.target(), template_id=TEMPLATE, variables=VARIABLES
    )


# ---------------------------------------------------------------- what is retried


@pytest.mark.parametrize(
    "refusal",
    [
        LLMInvalidRequestError("bad request", status_code=400),
        LLMAuthenticationError("bad key", status_code=401),
        LLMAuthenticationError("forbidden", status_code=403),
        LLMNotFoundError("nothing here", status_code=404),
        LLMModelNotFoundError("no such model", status_code=404),
        LLMInvalidRequestError("unprocessable", status_code=422),
        LLMSchemaRejected("bad schema", status_code=400),
        LLMContextOverflow(),
    ],
)
async def test_a_refused_request_is_recorded_once_and_never_resent(
    transaction: TransactionFactory, tmp_path: Path, refusal: LLMError
) -> None:
    waits = Waits()
    client = FailingClient(refusal, retry_policy=RetryPolicy(max_attempts=5))
    harness = _harness(transaction, tmp_path, client, waits)

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert client.calls == 1
    assert waits.seconds == []
    assert raised.value.error_type == "provider_error"
    assert [call.outcome for call in harness.invocations()] == [InvocationOutcome.PROVIDER_ERROR]


async def test_a_prompt_that_did_not_fit_fails_with_the_sentence_the_writer_is_shown(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = _harness(transaction, tmp_path, FailingClient(LLMContextOverflow()), Waits())

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.reason == "The prompt did not fit the model's context window."


@pytest.mark.parametrize(
    "failure",
    [
        LLMNetworkError("refused", reason="connect"),
        LLMProviderError("overloaded", status_code=529),
        LLMProviderError("bad gateway", status_code=502),
    ],
)
async def test_a_failure_that_may_pass_is_retried_with_a_doubling_wait(
    transaction: TransactionFactory, tmp_path: Path, failure: LLMError
) -> None:
    waits = Waits()
    client = FailingClient(failure, failure, retry_policy=RetryPolicy())
    client.script_response(TEMPLATE, VALID)
    harness = _harness(transaction, tmp_path, client, waits)

    result = await _generate(harness)

    assert result.value.reason == VALID["reason"]
    assert client.calls == 3
    # The policy's own default: not zero, and the same every run.
    assert waits.seconds == [1.0, 2.0]


async def test_a_rate_limit_waits_as_long_as_the_provider_asked(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    waits = Waits()
    client = FailingClient(
        LLMRateLimitError("slow down", retry_after=7.0),
        LLMRateLimitError("slow down", retry_after=3600.0),
        retry_policy=RetryPolicy(),
    )
    client.script_response(TEMPLATE, VALID)
    harness = _harness(transaction, tmp_path, client, waits)

    await _generate(harness)

    # Honoured, and capped: a provider cannot park the job for an hour.
    assert waits.seconds == [7.0, 30.0]


async def test_a_read_timeout_is_retried_only_once(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    waits = Waits()
    client = FailingClient(
        LLMTimeoutError("slow"),
        LLMTimeoutError("slow"),
        retry_policy=RetryPolicy(max_attempts=5),
    )
    client.script_response(TEMPLATE, VALID)
    harness = _harness(transaction, tmp_path, client, waits)

    with pytest.raises(GenerationFailed) as raised:
        await _generate(harness)

    assert raised.value.error_type == "timeout"
    assert client.calls == 2
    assert len(waits.seconds) == 1


async def test_one_read_timeout_does_not_end_the_call(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    client = FailingClient(LLMTimeoutError("slow"), retry_policy=RetryPolicy(max_attempts=5))
    client.script_response(TEMPLATE, VALID)
    harness = _harness(transaction, tmp_path, client, Waits())

    result = await _generate(harness)

    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.TIMEOUT,
        InvocationOutcome.ACCEPTED,
    ]


def test_a_connect_timeout_is_a_connection_failure_not_a_read_timeout() -> None:
    connect = transport_failure(httpx.ConnectTimeout("no answer"), label="client")
    read = transport_failure(httpx.ReadTimeout("no answer"), label="client")

    assert isinstance(connect, LLMNetworkError) and connect.reason == "connect"
    assert isinstance(read, LLMTimeoutError)


async def test_a_scripted_fake_does_not_wait_between_failures(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_failure(TEMPLATE, InjectableFailure.PROVIDER_ERROR)
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    assert harness.client.retry_policy.backoff_seconds == 0.0
    assert len(result.attempts) == 2


# ---------------------------------------------------------------- the feedback rung


async def test_the_feedback_rung_shows_the_model_its_own_rejected_answer(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_response(TEMPLATE, INVALID_ENUM)
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    first, second = harness.client.received_requests
    added = second.messages[len(first.messages) :]
    assert [message.role for message in added] == ["assistant", "user"]
    assert json.loads(added[0].content) == INVALID_ENUM
    assert "verdict" in added[1].content


async def test_an_empty_rejected_answer_adds_no_empty_turn(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_text(TEMPLATE, "   ")
    harness.client.script_response(TEMPLATE, VALID)

    await _generate(harness)

    second = harness.client.received_requests[1]
    assert [message.role for message in second.messages][-2:] != ["assistant", "user"]
    assert all(message.content.strip() for message in second.messages)


# ---------------------------------------------------------------- replies that cannot be read


@pytest.mark.parametrize(
    "reply",
    [
        '{"verdict": "supported", "reason": "ok", "n": ' + "9" * 5000 + "}",
        "[" * 100_000 + "]" * 100_000,
        '{"a":' * 50_000 + "1" + "}" * 50_000,
        "\ud800 not json",
    ],
)
async def test_a_reply_the_parser_chokes_on_is_recorded_as_invalid_json(
    transaction: TransactionFactory, tmp_path: Path, reply: str
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_text(TEMPLATE, reply)
    harness.client.script_response(TEMPLATE, VALID)

    result = await _generate(harness)

    assert [call.outcome for call in result.attempts] == [
        InvocationOutcome.INVALID_JSON,
        InvocationOutcome.ACCEPTED,
    ]
    assert len(result.attempts[0].error_message or "") < 400


# ---------------------------------------------------------------- prose


@pytest.mark.parametrize("reply", ["", "  \n "])
async def test_an_empty_answer_is_a_failed_text_generation(
    transaction: TransactionFactory, tmp_path: Path, reply: str
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_text(TEMPLATE, reply)

    with pytest.raises(GenerationFailed, match="empty answer") as raised:
        await _text(harness)

    assert raised.value.error_type == "provider_error"
    (stored,) = harness.invocations()
    assert stored.outcome is InvocationOutcome.PROVIDER_ERROR
    assert "empty answer" in (stored.error_message or "")


def _chat(body: dict[str, Any]) -> OpenAIClient:
    return OpenAIClient(
        model="example-model",
        base_url="https://api.example.com/v1",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=body)),
        retry_policy=RetryPolicy(max_attempts=2, backoff_seconds=0.0),
    )


@pytest.mark.parametrize(
    ("body", "error_type", "outcomes"),
    [
        (
            {"choices": [{"finish_reason": "content_filter", "message": {"content": "Half a"}}]},
            "refused",
            [InvocationOutcome.REFUSED],
        ),
        (
            {"error": {"message": "upstream unavailable"}},
            "provider_error",
            [InvocationOutcome.PROVIDER_ERROR, InvocationOutcome.PROVIDER_ERROR],
        ),
        (
            {"choices": [None]},
            "provider_error",
            [InvocationOutcome.PROVIDER_ERROR, InvocationOutcome.PROVIDER_ERROR],
        ),
        (
            {"choices": [{"finish_reason": "stop", "message": {"content": ""}}]},
            "provider_error",
            [InvocationOutcome.PROVIDER_ERROR],
        ),
    ],
)
async def test_a_200_that_is_not_an_answer_is_a_recorded_failure(
    transaction: TransactionFactory,
    tmp_path: Path,
    body: dict[str, Any],
    error_type: str,
    outcomes: list[InvocationOutcome],
) -> None:
    harness = build_harness(transaction, tmp_path)

    with pytest.raises(GenerationFailed) as raised:
        await harness.generator.generate_text(
            harness.operation,
            harness.target(client=_chat(body), api_type="openai_compatible"),
            template_id=TEMPLATE,
            variables=VARIABLES,
        )

    assert raised.value.error_type == error_type
    assert [call.outcome for call in harness.invocations()] == outcomes


# ---------------------------------------------------------------- the context window


async def test_a_targets_context_window_reaches_ollama_as_num_ctx(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    sent: list[dict[str, Any]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"message": {"content": "Prose."}, "done_reason": "stop"})

    client = OllamaClient(
        model="example-model",
        base_url="http://localhost:11434",
        transport=httpx.MockTransport(answer),
    )
    harness = build_harness(transaction, tmp_path)
    target = harness.target(client=client, api_type="ollama", context_window=16384)

    await harness.generator.generate_text(
        harness.operation, target, template_id=TEMPLATE, variables=VARIABLES
    )

    assert sent[0]["options"]["num_ctx"] == 16384
    assert target.runtime_config().context_window == 16384
    assert harness.target().runtime_config().context_window is None


# ---------------------------------------------------------------- error text


@pytest.mark.parametrize("key", ['sk-"quoted"\\key', "sk/with+plus=and&amp", "sk-plain-0123456789"])
def test_the_key_is_scrubbed_however_it_was_escaped(key: str) -> None:
    from urllib.parse import quote, quote_plus

    echoed = " | ".join(
        [key, json.dumps({"key": key}), quote(key, safe=""), quote_plus(key), f"?api_key={key}"]
    )

    cleaned = scrub(echoed, key)

    for spelling in (key, json.dumps(key)[1:-1], quote(key, safe=""), quote_plus(key)):
        assert spelling not in cleaned
    assert cleaned.count(REDACTED_KEY) >= 4


def test_credentials_in_a_url_never_reach_an_error_message() -> None:
    text = "redirected to https://user:hunter2@elsewhere.example.com/v1 and http://tok@host.example.com/"

    assert without_userinfo(text) == (
        "redirected to https://elsewhere.example.com/v1 and http://host.example.com/"
    )
    assert "hunter2" not in safe_detail(text, "")


async def test_a_redirect_carrying_credentials_is_reported_without_them() -> None:
    client = OpenAIClient(
        model="example-model",
        base_url="https://api.example.com/v1",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                302, headers={"location": "https://user:hunter2@elsewhere.example.com/v1"}
            )
        ),
    )

    with pytest.raises(LLMProviderError) as raised:
        await client.complete(LLMRequest(call_key="call", prompt="hi"))

    assert "hunter2" not in str(raised.value)
    assert "elsewhere.example.com" in str(raised.value)


@pytest.mark.parametrize("build", [OpenAIClient, AnthropicClient, OllamaClient])
@pytest.mark.parametrize("key", ["sk-tést", "sk-test\nx-injected: 1", "sk-\x00"])
def test_a_key_that_cannot_be_a_header_is_refused_at_construction(build: Any, key: str) -> None:
    with pytest.raises(EndpointValidationError, match="API key contains") as raised:
        build(model="example-model", base_url="https://api.example.com/v1", api_key=key)

    assert key not in str(raised.value)


@pytest.mark.parametrize("build", [OpenAIClient, AnthropicClient, OllamaClient])
@pytest.mark.parametrize(
    "base_url",
    ["https://api.example.com/v1\r\nhost: evil.example.com", "https://api.exam\x00ple.com", ""],
)
def test_a_base_url_that_cannot_be_called_is_refused_at_construction(
    build: Any, base_url: str
) -> None:
    with pytest.raises(EndpointValidationError):
        build(model="example-model", base_url=base_url)


def test_a_usable_key_is_trimmed_and_an_absent_one_is_empty() -> None:
    assert validate_api_key(f"  {KEY}\n") == KEY
    assert validate_api_key(None) == ""
    assert validate_api_key("   ") == ""


# ---------------------------------------------------------------- stream and complete agree


def _answering(response: httpx.Response | Exception) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(response, Exception):
            raise response
        return response

    return httpx.MockTransport(handler)


_CLIENTS: dict[str, Any] = {
    "openai": lambda transport: OpenAIClient(
        model="m", base_url="https://api.example.com/v1", api_key=KEY, transport=transport
    ),
    "anthropic": lambda transport: AnthropicClient(
        model="m", base_url="https://api.example.com", api_key=KEY, transport=transport
    ),
    "ollama": lambda transport: OllamaClient(
        model="m", base_url="http://localhost:11434", api_key=KEY, transport=transport
    ),
}

_FAILURES: list[Any] = [
    httpx.Response(400, json={"error": {"message": "bad request"}}),
    httpx.Response(401, json={"error": {"message": f"bad key {KEY}"}}),
    httpx.Response(403, json={"error": {"message": "forbidden"}}),
    httpx.Response(404, text="404 page not found"),
    httpx.Response(
        404, json={"error": {"message": "model m not found", "type": "not_found_error"}}
    ),
    httpx.Response(422, json={"error": {"message": "unprocessable"}}),
    httpx.Response(429, json={"error": {"message": "slow"}}, headers={"retry-after": "2"}),
    httpx.Response(500, text="exploded"),
    httpx.Response(529, json={"error": {"message": "overloaded"}}),
    httpx.Response(302, headers={"location": "https://elsewhere.example.com/"}),
    httpx.ConnectError("refused"),
    httpx.ConnectTimeout("no answer"),
    httpx.ReadTimeout("slow"),
]


@pytest.mark.parametrize("dialect", sorted(_CLIENTS))
@pytest.mark.parametrize(
    "failure", _FAILURES, ids=lambda f: getattr(f, "status_code", type(f).__name__)
)
async def test_a_stream_fails_exactly_as_a_completion_does(dialect: str, failure: Any) -> None:
    client = _CLIENTS[dialect](_answering(failure))
    request = LLMRequest(
        call_key="call",
        messages=(Message(role="user", content="hi"),),
        runtime=RuntimeConfig(provider=dialect, model="m"),
    )

    with pytest.raises(LLMError) as completed:
        await client.complete(request)
    with pytest.raises(LLMError) as streamed:
        _ = [chunk async for chunk in client.stream(request)]

    assert type(streamed.value) is type(completed.value)
    assert str(streamed.value) == str(completed.value)
    assert KEY not in str(streamed.value)
    assert streamed.value.retryable is completed.value.retryable
    if isinstance(completed.value, LLMRateLimitError):
        assert isinstance(streamed.value, LLMRateLimitError)
        assert streamed.value.retry_after == completed.value.retry_after == 2.0
