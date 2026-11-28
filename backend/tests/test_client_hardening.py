"""What the Chat Completions and Ollama clients owe an arbitrary endpoint."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from groundscribe.db import TransactionFactory
from groundscribe.llm.adapters import OllamaClient, OpenAIClient
from groundscribe.llm.capabilities import (
    ALL_STRUCTURED_OUTPUT_MODES,
    DeclaresStructuredOutputModes,
    ModelLister,
    ReportsCompatibility,
)
from groundscribe.llm.endpoint import MAX_ERROR_DETAIL, EndpointValidationError
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
    ModelListUnavailable,
)
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.generation import GenerationFailed
from groundscribe.llm.protocol import LLMRequest, RuntimeConfig
from groundscribe.provenance.schemas import Message
from llm_helpers import TEMPLATE, Assessment, build_harness

OPENAI_URL = "https://api.example.com/v1"
OLLAMA_URL = "http://localhost:11434"
KEY = "sk-test-0123456789abcdef"

CHAT_ANSWER = {"choices": [{"message": {"content": "ready"}, "finish_reason": "stop"}]}
OLLAMA_ANSWER = {"message": {"content": "ready"}, "done_reason": "stop"}


class Script:
    """A transport that answers with canned responses in order, repeating the last."""

    def __init__(self, *responses: httpx.Response | Exception) -> None:
        self._responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        index = min(len(self.requests), len(self._responses)) - 1
        response = self._responses[index]
        if isinstance(response, Exception):
            raise response
        return response

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.requests]

    @property
    def urls(self) -> list[str]:
        return [str(request.url) for request in self.requests]


def _openai(script: Script, **kwargs: Any) -> OpenAIClient:
    settings: dict[str, Any] = {"base_url": OPENAI_URL, "api_key": KEY} | kwargs
    return OpenAIClient(model="example-model", transport=httpx.MockTransport(script), **settings)


def _ollama(script: Script, **kwargs: Any) -> OllamaClient:
    settings: dict[str, Any] = {"base_url": OLLAMA_URL} | kwargs
    return OllamaClient(model="example-model", transport=httpx.MockTransport(script), **settings)


def _request(**runtime: Any) -> LLMRequest:
    return LLMRequest(
        call_key="call",
        messages=(Message(role="user", content="hi"),),
        runtime=RuntimeConfig(provider="openai", model="example-model", **runtime),
    )


def _chat_error(status: int, message: str, code: str | None = None) -> httpx.Response:
    error: dict[str, Any] = {"message": message}
    if code:
        error["code"] = code
    return httpx.Response(status, json={"error": error})


def _sse(*frames: dict[str, Any]) -> str:
    return "\n".join([*(f"data: {json.dumps(frame)}" for frame in frames), "data: [DONE]", ""])


# ---------------------------------------------------------------- the base URL


@pytest.mark.parametrize("entered", [OPENAI_URL, f"{OPENAI_URL}/", f"  {OPENAI_URL}//  "])
async def test_chat_completions_is_appended_to_the_base_url_as_entered(entered: str) -> None:
    script = Script(httpx.Response(200, json=CHAT_ANSWER))

    await _openai(script, base_url=entered).complete(_request())

    assert script.urls == [f"{OPENAI_URL}/chat/completions"]


async def test_no_version_segment_is_guessed_for_an_openai_compatible_endpoint() -> None:
    script = Script(httpx.Response(200, json=CHAT_ANSWER))

    await _openai(script, base_url="https://api.example.com/api/v3").complete(_request())

    assert script.urls == ["https://api.example.com/api/v3/chat/completions"]


@pytest.mark.parametrize("entered", [OLLAMA_URL, f"{OLLAMA_URL}/", f"{OLLAMA_URL}/api"])
async def test_the_ollama_base_url_is_the_server_root_with_or_without_api(entered: str) -> None:
    script = Script(httpx.Response(200, json=OLLAMA_ANSWER))

    await _ollama(script, base_url=entered).complete(_request())

    assert script.urls == [f"{OLLAMA_URL}/api/chat"]


@pytest.mark.parametrize(
    ("build", "entered"),
    [
        (OpenAIClient, f"{OPENAI_URL}/chat/completions"),
        (OpenAIClient, "ftp://api.example.com/v1"),
        (OpenAIClient, f"https://user:{KEY}@api.example.com/v1"),
        (OllamaClient, f"{OLLAMA_URL}/api/chat"),
        (OllamaClient, "localhost:11434"),
    ],
)
def test_an_unusable_base_url_is_refused_at_construction(build: Any, entered: str) -> None:
    with pytest.raises(EndpointValidationError) as raised:
        build(model="example-model", base_url=entered)

    assert KEY not in str(raised.value)


# ---------------------------------------------------------------- the key


def test_the_key_never_appears_in_a_repr() -> None:
    script = Script(httpx.Response(200, json=CHAT_ANSWER))

    for client in (_openai(script), _ollama(script, api_key=KEY)):
        assert KEY not in repr(client)
        assert "api_key=<set>" in repr(client)
        assert KEY not in str(vars(client).keys())
    assert "api_key=<none>" in repr(_ollama(script))


async def test_an_ollama_server_behind_a_key_gets_it_as_a_bearer_token() -> None:
    script = Script(httpx.Response(200, json=OLLAMA_ANSWER))

    await _ollama(script, api_key=KEY).complete(_request())

    assert script.requests[0].headers["authorization"] == f"Bearer {KEY}"


async def test_an_ollama_error_echoing_the_key_is_scrubbed() -> None:
    script = Script(httpx.Response(500, json={"error": f"bad token {KEY}"}))

    with pytest.raises(LLMProviderError) as raised:
        await _ollama(script, api_key=KEY).complete(_request())

    assert KEY not in str(raised.value)


# ---------------------------------------------------------------- redirects, bodies


@pytest.mark.parametrize("build", [_openai, _ollama])
async def test_a_redirect_is_reported_and_never_followed(build: Any) -> None:
    script = Script(
        httpx.Response(302, headers={"location": "https://elsewhere.example.com/chat"}),
        httpx.Response(200, json=CHAT_ANSWER),
    )

    with pytest.raises(LLMProviderError, match="redirects are not followed") as raised:
        await build(script).complete(_request())

    assert raised.value.status_code == 302
    assert len(script.requests) == 1


@pytest.mark.parametrize("build", [_openai, _ollama])
async def test_a_long_error_body_is_cut_before_it_is_raised(build: Any) -> None:
    script = Script(httpx.Response(500, text="<html>" + "x" * 5000 + "</html>"))

    with pytest.raises(LLMProviderError) as raised:
        await build(script).complete(_request())

    assert "[truncated]" in str(raised.value)
    assert len(str(raised.value)) < MAX_ERROR_DETAIL + 80


@pytest.mark.parametrize("build", [_openai, _ollama])
@pytest.mark.parametrize("body", ["<html>welcome</html>", "[1, 2]"])
async def test_a_page_that_is_not_an_api_is_a_failure_not_an_empty_answer(
    build: Any, body: str
) -> None:
    with pytest.raises(LLMProviderError, match="not a JSON object") as raised:
        await build(Script(httpx.Response(200, text=body))).complete(_request())

    assert raised.value.status_code == 200


# ---------------------------------------------------------------- statuses


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (_chat_error(401, "Incorrect API key provided"), LLMAuthenticationError),
        (_chat_error(403, "forbidden"), LLMAuthenticationError),
        (
            _chat_error(404, "The model `x` does not exist", "model_not_found"),
            LLMModelNotFoundError,
        ),
        (_chat_error(404, "model x not found"), LLMModelNotFoundError),
        (_chat_error(400, "Unknown model: x"), LLMModelNotFoundError),
        (_chat_error(400, "invalid thing", "model_not_found"), LLMModelNotFoundError),
        (_chat_error(404, "Invalid URL (POST /chat/completions)"), LLMNotFoundError),
        (httpx.Response(404, text="404 page not found"), LLMNotFoundError),
        (_chat_error(400, "this model does not support temperature"), LLMInvalidRequestError),
        (_chat_error(422, "unprocessable"), LLMInvalidRequestError),
        (_chat_error(409, "conflict"), LLMProviderError),
    ],
)
async def test_chat_completions_statuses_say_which_field_is_wrong(
    response: httpx.Response, expected: type
) -> None:
    with pytest.raises(expected) as raised:
        await _openai(Script(response)).complete(_request())

    assert type(raised.value) is expected


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.Response(401, json={"error": "unauthorized"}), LLMAuthenticationError),
        (httpx.Response(404, json={"error": "model 'x' not found"}), LLMModelNotFoundError),
        (httpx.Response(404, text="404 page not found"), LLMNotFoundError),
    ],
)
async def test_ollama_statuses_say_which_field_is_wrong(
    response: httpx.Response, expected: type
) -> None:
    with pytest.raises(expected) as raised:
        await _ollama(Script(response)).complete(_request())

    assert type(raised.value) is expected


@pytest.mark.parametrize("build", [_openai, _ollama])
async def test_a_rate_limit_carries_the_wait_the_endpoint_named(build: Any) -> None:
    script = Script(httpx.Response(429, json={"error": "slow"}, headers={"retry-after": "3"}))

    with pytest.raises(LLMRateLimitError) as raised:
        await build(script).complete(_request())

    assert raised.value.retry_after == 3.0


# ---------------------------------------------------------------- degrading, reported


async def test_an_endpoint_that_only_knows_max_tokens_gets_the_budget_under_that_name() -> None:
    script = Script(
        _chat_error(400, "Unrecognized request argument supplied: max_completion_tokens"),
        httpx.Response(200, json=CHAT_ANSWER),
    )
    client = _openai(script)

    response = await client.complete(_request(max_output_tokens=64))
    await client.complete(_request(max_output_tokens=32))

    assert response.text == "ready"
    first, second, third = script.bodies
    assert first["max_completion_tokens"] == 64
    assert second["max_tokens"] == 64
    assert "max_completion_tokens" not in second
    # Remembered: the next call goes out right the first time.
    assert third["max_tokens"] == 32
    assert "max_completion_tokens" not in third
    assert client.output_budget_parameter == "max_tokens"
    assert client.compatibility_notes == (
        "This endpoint does not accept max_completion_tokens, so the output "
        "budget is sent under the older name max_tokens.",
    )


async def test_the_older_budget_name_can_be_chosen_up_front() -> None:
    script = Script(httpx.Response(200, json=CHAT_ANSWER))
    client = _openai(script, output_budget_parameter="max_tokens")

    await client.complete(_request(max_output_tokens=64))

    assert script.bodies[0]["max_tokens"] == 64
    assert "max_completion_tokens" not in script.bodies[0]
    assert len(script.requests) == 1
    assert client.compatibility_notes == ()


async def test_a_400_about_something_else_is_not_adapted_to() -> None:
    script = Script(_chat_error(400, "messages: field required"))
    client = _openai(script)

    with pytest.raises(LLMProviderError):
        await client.complete(_request(max_output_tokens=64))

    assert len(script.requests) == 1
    assert client.output_budget_parameter == "max_completion_tokens"


async def test_a_request_without_a_budget_is_never_resent() -> None:
    script = Script(_chat_error(400, "max_completion_tokens is required"))

    with pytest.raises(LLMProviderError):
        await _openai(script).complete(_request())

    assert len(script.requests) == 1


async def test_an_endpoint_without_stream_options_streams_without_usage() -> None:
    script = Script(
        _chat_error(400, "Unknown parameter: 'stream_options'"),
        httpx.Response(200, text=_sse({"choices": [{"delta": {"content": "ready"}}]})),
    )
    client = _openai(script)

    chunks = [chunk async for chunk in client.stream(_request())]
    again = [chunk async for chunk in client.stream(_request())]

    assert "".join(chunk.text for chunk in chunks) == "ready"
    assert "".join(chunk.text for chunk in again) == "ready"
    assert chunks[-1].usage is None
    assert "stream_options" in script.bodies[0]
    assert "stream_options" not in script.bodies[1]
    assert "stream_options" not in script.bodies[2]
    assert client.compatibility_notes == (
        "This endpoint does not accept stream_options, so streamed replies carry no token counts.",
    )


async def test_both_adaptations_can_be_needed_by_one_stream() -> None:
    script = Script(
        _chat_error(400, "unsupported parameter: stream_options"),
        _chat_error(422, "extra fields not permitted: max_completion_tokens"),
        httpx.Response(200, text=_sse({"choices": [{"delta": {"content": "ready"}}]})),
    )
    client = _openai(script)

    chunks = [chunk async for chunk in client.stream(_request(max_output_tokens=8))]

    assert "".join(chunk.text for chunk in chunks) == "ready"
    assert len(script.requests) == 3
    assert script.bodies[2]["max_tokens"] == 8
    assert len(client.compatibility_notes) == 2


def test_clients_declare_their_optional_capabilities() -> None:
    script = Script(httpx.Response(200, json=CHAT_ANSWER))

    for client in (_openai(script), _ollama(script)):
        assert isinstance(client, ModelLister)
        assert isinstance(client, DeclaresStructuredOutputModes)
        assert client.structured_output_modes == ALL_STRUCTURED_OUTPUT_MODES
    assert isinstance(_openai(script), ReportsCompatibility)
    assert not isinstance(FakeLLMClient(), ModelLister)


# ---------------------------------------------------------------- streams that fail


async def test_an_error_status_on_a_stream_is_read_before_it_is_reported() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        body = json.dumps({"error": {"message": f"bad key {KEY}"}}).encode()
        return httpx.Response(401, stream=httpx.ByteStream(body))

    client = OpenAIClient(
        model="example-model",
        base_url=OPENAI_URL,
        api_key=KEY,
        transport=httpx.MockTransport(refuse),
    )

    with pytest.raises(LLMAuthenticationError) as raised:
        _ = [chunk async for chunk in client.stream(_request())]

    assert "bad key" in str(raised.value)
    assert KEY not in str(raised.value)


async def test_an_error_frame_inside_a_chat_stream_is_raised() -> None:
    frames = _sse(
        {"choices": [{"delta": {"content": "Hel"}}]},
        {"error": {"message": f"upstream died {KEY}", "code": "server_error"}},
    )
    received: list[str] = []

    with pytest.raises(LLMProviderError, match="while streaming") as raised:
        async for chunk in _openai(Script(httpx.Response(200, text=frames))).stream(_request()):
            received.append(chunk.text)

    assert received == ["Hel"]
    assert KEY not in str(raised.value)


async def test_an_error_frame_inside_an_ollama_stream_is_raised() -> None:
    frames = '{"message": {"content": "Hel"}}\n[1]\n{"error": "model crashed"}\n'

    with pytest.raises(LLMProviderError, match="model crashed"):
        _ = [c async for c in _ollama(Script(httpx.Response(200, text=frames))).stream(_request())]


@pytest.mark.parametrize("build", [_openai, _ollama])
@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.ConnectError("no route"), LLMNetworkError),
        (httpx.ReadTimeout("slow"), LLMTimeoutError),
    ],
)
async def test_a_stream_that_cannot_connect_is_typed(
    build: Any, failure: Exception, expected: type
) -> None:
    with pytest.raises(expected):
        _ = [chunk async for chunk in build(Script(failure)).stream(_request())]


async def test_a_stream_frame_that_is_not_an_object_is_skipped() -> None:
    frames = "data: 7\n" + _sse({"choices": [{"delta": {"content": "ok"}}], "usage": None})

    chunks = [c async for c in _openai(Script(httpx.Response(200, text=frames))).stream(_request())]

    assert [chunk.text for chunk in chunks if chunk.text] == ["ok"]
    assert chunks[0].usage is None


# ---------------------------------------------------------------- model lists


async def test_chat_completions_lists_models_under_the_base_url() -> None:
    script = Script(httpx.Response(200, json={"data": [{"id": "model-a"}, {"id": "model-b"}, {}]}))

    assert await _openai(script).list_models() == ("model-a", "model-b")
    assert script.urls == [f"{OPENAI_URL}/models"]
    assert script.requests[0].method == "GET"
    assert script.requests[0].headers["authorization"] == f"Bearer {KEY}"


async def test_ollama_lists_the_models_it_has_pulled() -> None:
    script = Script(
        httpx.Response(200, json={"models": [{"name": "small:latest"}, {"model": "other:1"}, 3]})
    )

    assert await _ollama(script).list_models() == ("small:latest", "other:1")
    assert script.urls == [f"{OLLAMA_URL}/api/tags"]


@pytest.mark.parametrize("build", [_openai, _ollama])
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, text="not found"),
        httpx.Response(405),
        httpx.Response(501),
        httpx.Response(200, json={"unexpected": "shape"}),
    ],
)
async def test_an_endpoint_without_a_model_list_says_so(
    build: Any, response: httpx.Response
) -> None:
    with pytest.raises(ModelListUnavailable):
        await build(Script(response)).list_models()


@pytest.mark.parametrize("build", [_openai, _ollama])
@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.Response(401, json={"error": "unauthorized"}), LLMAuthenticationError),
        (httpx.Response(500, text="exploded"), LLMProviderError),
        (httpx.ConnectError("no route"), LLMNetworkError),
    ],
)
async def test_a_failed_model_list_is_typed(
    build: Any, response: httpx.Response | Exception, expected: type
) -> None:
    with pytest.raises(expected):
        await build(Script(response)).list_models()


# ---------------------------------------------------------------- not retried


async def test_a_rejected_key_is_recorded_once_and_never_resent(
    transaction: TransactionFactory, tmp_path: Path
) -> None:
    harness = build_harness(transaction, tmp_path)
    harness.client.script_failure(TEMPLATE, InjectableFailure.AUTHENTICATION)

    with pytest.raises(GenerationFailed) as raised:
        await harness.generator.generate(
            harness.operation,
            harness.target(),
            template_id=TEMPLATE,
            variables={"claim": "Latency fell by 40%."},
            schema=Assessment,
        )

    assert raised.value.error_type == "provider_error"
    assert len(harness.client.received_requests) == 1
    assert len(harness.invocations()) == 1
