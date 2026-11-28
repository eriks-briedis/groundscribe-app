"""The Messages API adapter, asserted against what it actually sends."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from groundscribe.llm.adapters.anthropic import (
    API_VERSION,
    DEFAULT_MAX_TOKENS,
    AnthropicClient,
    schema_rejected,
)
from groundscribe.llm.endpoint import MAX_ERROR_DETAIL, EndpointValidationError
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
    ModelListUnavailable,
)
from groundscribe.llm.protocol import LLMClient, LLMRequest, RuntimeConfig
from groundscribe.provenance.schemas import Message, TokenUsage

BASE_URL = "https://api.example.com"
KEY = "sk-test-0123456789abcdef"

ANSWER = {
    "id": "msg_1",
    "type": "message",
    "role": "assistant",
    "model": "example-model",
    "content": [{"type": "text", "text": '{"ok": true}'}],
    "stop_reason": "end_turn",
    "usage": {"input_tokens": 12, "output_tokens": 5},
}


class Recorder:
    """A transport that answers with one canned response and keeps every request."""

    def __init__(self, response: httpx.Response | Exception) -> None:
        self._response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response

    @property
    def body(self) -> dict[str, Any]:
        loaded: dict[str, Any] = json.loads(self.requests[-1].content)
        return loaded


def _client(handler: Recorder, *, api_key: str | None = KEY, **kwargs: Any) -> AnthropicClient:
    settings: dict[str, Any] = {"model": "example-model", "base_url": BASE_URL} | kwargs
    return AnthropicClient(api_key=api_key, transport=httpx.MockTransport(handler), **settings)


def _answering(body: dict[str, Any] | None = None) -> Recorder:
    return Recorder(httpx.Response(200, json=ANSWER if body is None else body))


def _runtime(**settings: Any) -> RuntimeConfig:
    return RuntimeConfig(provider="anthropic", model="example-model", **settings)


def _request(**fields: Any) -> LLMRequest:
    return LLMRequest(call_key="call", messages=(Message(role="user", content="hi"),), **fields)


def _error(status: int, kind: str, message: str, **kwargs: Any) -> httpx.Response:
    body = {"type": "error", "error": {"type": kind, "message": message}}
    return httpx.Response(status, json=body, **kwargs)


# ---------------------------------------------------------------- configuration


def test_the_client_satisfies_the_protocol() -> None:
    assert isinstance(AnthropicClient(model="example-model", base_url=BASE_URL), LLMClient)


def test_there_is_no_default_endpoint() -> None:
    with pytest.raises(TypeError, match="base_url"):
        AnthropicClient(model="example-model")  # type: ignore[call-arg]


def test_nothing_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-from-the-environment")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "token-from-the-environment")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example.com")

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.com:3128")

    client = AnthropicClient(model="example-model", base_url=BASE_URL)

    http = client._client()
    assert http.trust_env is False
    assert http.follow_redirects is False
    assert http._mounts == {}
    assert client._base_url == BASE_URL
    assert client._headers() == {
        "content-type": "application/json",
        "anthropic-version": API_VERSION,
    }


async def test_the_key_and_address_given_are_the_ones_used() -> None:
    handler = _answering()

    await _client(handler).complete(_request())

    sent = handler.requests[0]
    assert sent.method == "POST"
    assert str(sent.url) == f"{BASE_URL}/v1/messages"
    assert sent.headers["x-api-key"] == KEY
    assert sent.headers["anthropic-version"] == "2023-06-01"
    assert "authorization" not in sent.headers


async def test_only_the_documented_headers_are_sent() -> None:
    handler = _answering()

    await _client(handler).complete(_request())

    ours = set(handler.requests[0].headers) - {
        "host",
        "accept",
        "accept-encoding",
        "connection",
        "content-length",
        "user-agent",
    }
    assert ours == {"content-type", "anthropic-version", "x-api-key"}
    assert handler.requests[0].headers["user-agent"].startswith("python-httpx")


@pytest.mark.parametrize("api_key", [None, "", "   "])
async def test_without_a_key_no_key_header_is_sent(api_key: str | None) -> None:
    handler = _answering()

    await _client(handler, api_key=api_key).complete(_request())

    assert "x-api-key" not in handler.requests[0].headers


@pytest.mark.parametrize(
    "entered",
    [BASE_URL, f"{BASE_URL}/", f"{BASE_URL}/v1", f"{BASE_URL}/v1/"],
)
async def test_the_base_url_may_be_entered_with_or_without_the_version(entered: str) -> None:
    handler = _answering()

    await _client(handler, base_url=entered).complete(_request())

    assert str(handler.requests[0].url) == f"{BASE_URL}/v1/messages"


@pytest.mark.parametrize(
    "entered",
    [f"{BASE_URL}/v1/messages", "ftp://api.example.com", f"https://user:{KEY}@api.example.com"],
)
def test_an_unusable_base_url_is_refused_at_construction(entered: str) -> None:
    with pytest.raises(EndpointValidationError) as raised:
        AnthropicClient(model="example-model", base_url=entered)

    assert KEY not in str(raised.value)


def test_metadata_names_the_model_and_the_client_build() -> None:
    client = _client(_answering(), model_revision="r1")

    assert client.metadata.provider == "anthropic"
    assert client.metadata.model == "example-model"
    assert client.metadata.model_revision == "r1"
    assert client.metadata.api_version == API_VERSION
    assert client.retry_policy.max_attempts == 3


def test_the_key_never_appears_in_the_repr() -> None:
    assert KEY not in repr(_client(_answering()))
    assert "api_key=<set>" in repr(_client(_answering()))
    assert "api_key=<none>" in repr(_client(_answering(), api_key=None))


def test_there_is_no_json_mode_in_this_dialect() -> None:
    assert _client(_answering()).structured_output_modes == (
        StructuredOutputMode.NATIVE_SCHEMA,
        StructuredOutputMode.PROMPTED,
    )


# ---------------------------------------------------------------- the payload


def test_a_bare_request_sends_the_model_the_messages_and_the_required_budget() -> None:
    payload = _client(_answering()).build_payload(LLMRequest(call_key="call", prompt="hello"))

    assert payload == {
        "model": "example-model",
        "max_tokens": DEFAULT_MAX_TOKENS,
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_the_default_budget_is_the_clients_to_set() -> None:
    client = _client(_answering(), default_max_tokens=900)

    assert client.build_payload(_request())["max_tokens"] == 900
    assert client.build_payload(_request(runtime=_runtime()))["max_tokens"] == 900


def test_the_default_budget_leaves_room_for_a_model_that_thinks_first() -> None:
    assert DEFAULT_MAX_TOKENS == 16384
    assert _client(_answering()).build_payload(_request())["max_tokens"] == 16384


@pytest.mark.parametrize("budget", [100, 64_000])
def test_a_budget_the_request_names_beats_every_default(budget: int) -> None:
    client = _client(_answering(), default_max_tokens=900)

    payload = client.build_payload(_request(runtime=_runtime(max_output_tokens=budget)))

    assert payload["max_tokens"] == budget


def test_system_messages_become_the_system_field() -> None:
    request = LLMRequest(
        call_key="call",
        messages=(
            Message(role="system", content="You assess claims."),
            Message(role="user", content="first"),
            Message(role="assistant", content="answer"),
            Message(role="system", content="Be terse."),
            Message(role="user", content="second"),
        ),
    )

    payload = _client(_answering()).build_payload(request)

    assert payload["system"] == "You assess claims.\n\nBe terse."
    assert payload["messages"] == [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "answer"},
        {"role": "user", "content": "second"},
    ]


def test_only_the_settings_the_request_names_are_sent() -> None:
    payload = _client(_answering()).build_payload(
        _request(
            runtime=_runtime(
                temperature=0.2,
                top_p=0.9,
                seed=7,
                max_output_tokens=256,
                stop_sequences=("END",),
                reasoning_effort="low",
                structured_output_mode=StructuredOutputMode.NONE,
            )
        )
    )

    assert payload == {
        "model": "example-model",
        "max_tokens": 256,
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0.2,
        "top_p": 0.9,
        "stop_sequences": ["END"],
        "output_config": {"effort": "low"},
    }


def test_the_runtime_names_the_model_that_is_called() -> None:
    runtime = RuntimeConfig(provider="anthropic", model="another-model")

    assert _client(_answering()).build_payload(_request(runtime=runtime))["model"] == (
        "another-model"
    )


def test_a_schema_is_enforced_only_under_native_schema() -> None:
    client = _client(_answering())
    schema = {"type": "object", "properties": {"ok": {"type": "boolean", "default": True}}}

    def output_config(mode: StructuredOutputMode, **fields: Any) -> Any:
        request = _request(runtime=_runtime(structured_output_mode=mode), **fields)
        return client.build_payload(request).get("output_config")

    assert output_config(StructuredOutputMode.NATIVE_SCHEMA, output_schema=schema) == {
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
                "additionalProperties": False,
            },
        }
    }
    assert output_config(StructuredOutputMode.NATIVE_SCHEMA) is None
    assert output_config(StructuredOutputMode.JSON_MODE, output_schema=schema) is None
    assert output_config(StructuredOutputMode.PROMPTED, output_schema=schema) is None
    assert output_config(StructuredOutputMode.NONE) is None


# ---------------------------------------------------------------- the answer


async def test_the_answer_is_returned_as_text_with_its_usage() -> None:
    response = await _client(_answering()).complete(_request())

    assert response.text == '{"ok": true}'
    assert response.output == {}
    assert response.stop_reason == "end_turn"
    assert response.refusal is None
    assert response.usage == TokenUsage(input_tokens=12, output_tokens=5)


async def test_text_blocks_are_joined_and_reasoning_is_left_out() -> None:
    body = ANSWER | {
        "content": [
            {"type": "thinking", "thinking": "let me think", "signature": "s"},
            {"type": "text", "text": "Hel"},
            "not a block",
            {"type": "text", "text": "lo"},
        ]
    }

    response = await _client(_answering(body)).complete(_request())

    assert response.text == "Hello"


async def test_cached_tokens_are_counted_into_the_prompt_total() -> None:
    body = ANSWER | {
        "usage": {
            "input_tokens": 10,
            "output_tokens": 5,
            "cache_read_input_tokens": 100,
            "cache_creation_input_tokens": 20,
        }
    }

    response = await _client(_answering(body)).complete(_request())

    assert response.usage == TokenUsage(input_tokens=130, output_tokens=5, cached_input_tokens=100)


async def test_unreported_cache_figures_stay_unknown() -> None:
    response = await _client(_answering(ANSWER | {"usage": None})).complete(_request())

    assert response.usage == TokenUsage()
    assert response.usage.cached_input_tokens is None


@pytest.mark.parametrize(
    ("stop_reason", "expected", "truncated"),
    [
        ("max_tokens", "length", True),
        ("model_context_window_exceeded", "length", True),
        ("end_turn", "end_turn", False),
        ("stop_sequence", "stop_sequence", False),
        ("tool_use", "tool_use", False),
        (None, None, False),
    ],
)
async def test_running_out_of_budget_is_reported_as_a_length_stop(
    stop_reason: str | None, expected: str | None, truncated: bool
) -> None:
    response = await _client(_answering(ANSWER | {"stop_reason": stop_reason})).complete(_request())

    assert response.stop_reason == expected
    assert response.truncated is truncated


@pytest.mark.parametrize(
    ("stop_details", "says"),
    [
        ({"type": "refusal", "category": "cyber", "explanation": "Not this."}, "Not this."),
        ({"type": "refusal", "category": "cyber"}, "category: cyber"),
        (None, "the model declined to answer"),
    ],
)
async def test_a_refusal_is_a_response_not_an_error(
    stop_details: dict[str, Any] | None, says: str
) -> None:
    body: dict[str, Any] = ANSWER | {
        "content": [],
        "stop_reason": "refusal",
        "stop_details": stop_details,
    }

    response = await _client(_answering(body)).complete(_request())

    assert response.refusal is not None
    assert says in response.refusal
    assert response.stop_reason == "refusal"


async def test_a_tool_use_block_is_not_part_of_the_answer() -> None:
    body = ANSWER | {
        "content": [
            {"type": "text", "text": "Looking it up."},
            {"type": "tool_use", "id": "toolu_1", "name": "lookup", "input": {"q": 1}},
        ],
    }

    response = await _client(_answering(body)).complete(_request())

    assert response.text == "Looking it up."


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"content": None},
        {"content": 7},
        {"content": [], "usage": {"input_tokens": "many"}},
        {"content": [], "usage": {"input_tokens": 1, "cache_read_input_tokens": [1]}},
    ],
)
async def test_a_malformed_answer_is_a_provider_error(body: dict[str, Any]) -> None:
    with pytest.raises(LLMProviderError, match="not a message"):
        await _client(_answering(body)).complete(_request())


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (
            {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}},
            LLMProviderError,
        ),
        ({"error": {"type": "authentication_error", "message": "bad"}}, LLMAuthenticationError),
        ({"type": "error", "error": "plain words"}, LLMProviderError),
    ],
)
async def test_an_error_body_under_a_200_is_a_failure(body: dict[str, Any], expected: type) -> None:
    with pytest.raises(expected):
        await _client(_answering(body)).complete(_request())


async def test_non_numeric_token_counts_in_a_stream_are_a_provider_error() -> None:
    frames = 'data: {"type": "message_delta", "usage": {"output_tokens": "many"}}\n'

    with pytest.raises(LLMProviderError, match="not numbers"):
        _ = [
            c async for c in _client(Recorder(httpx.Response(200, text=frames))).stream(_request())
        ]


# ---------------------------------------------------------------- failures


@pytest.mark.parametrize(
    ("response", "expected", "retryable"),
    [
        (_error(401, "authentication_error", "invalid x-api-key"), LLMAuthenticationError, False),
        (_error(403, "permission_error", "not allowed"), LLMAuthenticationError, False),
        (_error(404, "not_found_error", "model: nope"), LLMModelNotFoundError, False),
        (_error(404, "not_found_error", "Not Found"), LLMNotFoundError, False),
        (httpx.Response(404, text="<html>404</html>"), LLMNotFoundError, False),
        (_error(429, "rate_limit_error", "slow down"), LLMRateLimitError, True),
        (_error(500, "api_error", "internal"), LLMProviderError, True),
        (_error(529, "overloaded_error", "Overloaded"), LLMProviderError, True),
        (httpx.Response(502, text="bad gateway"), LLMProviderError, True),
        (httpx.Response(400, json=["unexpected", "shape"]), LLMInvalidRequestError, False),
        (
            _error(422, "invalid_request_error", "max_tokens: too large"),
            LLMInvalidRequestError,
            False,
        ),
        (_error(413, "request_too_large", "too large"), LLMInvalidRequestError, False),
        (httpx.Response(408, text="upstream timeout"), LLMProviderError, True),
        (
            _error(400, "invalid_request_error", "output_config.format.schema: unsupported"),
            LLMSchemaRejected,
            False,
        ),
        (httpx.ReadTimeout("too slow"), LLMTimeoutError, True),
        (httpx.ConnectError("no route"), LLMNetworkError, True),
    ],
)
async def test_failures_are_typed(
    response: httpx.Response | Exception, expected: type, retryable: bool
) -> None:
    with pytest.raises(expected) as raised:
        await _client(Recorder(response)).complete(_request())

    assert type(raised.value) is expected
    assert isinstance(raised.value, LLMError)
    assert raised.value.retryable is retryable


async def test_an_error_keeps_its_status() -> None:
    with pytest.raises(LLMProviderError) as raised:
        await _client(Recorder(_error(529, "overloaded_error", "Overloaded"))).complete(_request())

    assert raised.value.status_code == 529
    assert "overloaded" in str(raised.value)


async def test_a_rate_limit_carries_the_wait_the_endpoint_named() -> None:
    limited = _error(429, "rate_limit_error", "slow down", headers={"retry-after": "7"})

    with pytest.raises(LLMRateLimitError) as raised:
        await _client(Recorder(limited)).complete(_request())

    assert raised.value.retry_after == 7.0


async def test_an_error_type_is_honoured_when_a_gateway_changed_the_status() -> None:
    with pytest.raises(LLMAuthenticationError):
        await _client(Recorder(_error(400, "authentication_error", "bad key"))).complete(_request())


async def test_the_key_is_scrubbed_from_anything_raised() -> None:
    echoed = _error(401, "authentication_error", f"bad key {KEY} supplied")

    with pytest.raises(LLMAuthenticationError) as raised:
        await _client(Recorder(echoed)).complete(_request())

    assert KEY not in str(raised.value)
    assert "[REDACTED:api_key]" in str(raised.value)


async def test_a_transport_error_naming_the_key_is_scrubbed_too() -> None:
    with pytest.raises(LLMNetworkError) as raised:
        await _client(Recorder(httpx.ConnectError(f"failed with {KEY}"))).complete(_request())

    assert KEY not in str(raised.value)


async def test_a_long_error_body_is_cut_before_it_is_raised() -> None:
    page = httpx.Response(500, text="<html>" + "x" * 5000 + "</html>")

    with pytest.raises(LLMProviderError) as raised:
        await _client(Recorder(page)).complete(_request())

    assert len(str(raised.value)) < MAX_ERROR_DETAIL + 80
    assert "[truncated]" in str(raised.value)


async def test_a_redirect_is_reported_and_never_followed() -> None:
    handler = Recorder(
        httpx.Response(307, headers={"location": "https://elsewhere.example.com/v1/messages"})
    )

    with pytest.raises(LLMProviderError, match="redirects are not followed") as raised:
        await _client(handler).complete(_request())

    assert raised.value.status_code == 307
    assert [str(request.url) for request in handler.requests] == [f"{BASE_URL}/v1/messages"]


@pytest.mark.parametrize("body", ["<html>welcome</html>", "[1, 2]"])
async def test_a_page_that_is_not_an_api_is_a_failure_not_an_empty_answer(body: str) -> None:
    with pytest.raises(LLMProviderError, match="not a JSON object") as raised:
        await _client(Recorder(httpx.Response(200, text=body))).complete(_request())

    assert raised.value.status_code == 200


def test_schema_rejection_is_read_off_the_message() -> None:
    assert schema_rejected("output_config.format: Extra inputs are not permitted") is True
    assert schema_rejected("Invalid JSON schema: recursion is not supported") is True
    assert schema_rejected("max_tokens: field required") is False


# ---------------------------------------------------------------- streaming


def _sse(*events: dict[str, Any] | str) -> str:
    lines: list[str] = []
    for event in events:
        if isinstance(event, str):
            lines.append(event)
        else:
            lines.extend([f"event: {event['type']}", f"data: {json.dumps(event)}", ""])
    return "\n".join(lines)


async def test_streaming_yields_text_then_the_whole_usage() -> None:
    frames = _sse(
        {
            "type": "message_start",
            "message": {"usage": {"input_tokens": 3, "cache_read_input_tokens": 4}},
        },
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}},
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": "hmm"},
        },
        {"type": "ping"},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Hel"}},
        "data: {not json",
        "data: 7",
        ": keep-alive",
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "lo"}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": ""}},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 2},
        },
        {"type": "message_stop"},
    )
    handler = Recorder(httpx.Response(200, text=frames))

    chunks = [chunk async for chunk in _client(handler).stream(_request())]

    assert [chunk.text for chunk in chunks if chunk.text] == ["Hel", "lo"]
    assert chunks[-1].usage == TokenUsage(input_tokens=7, output_tokens=2, cached_input_tokens=4)
    assert handler.body["stream"] is True
    assert str(handler.requests[0].url) == f"{BASE_URL}/v1/messages"


async def test_a_stream_refused_at_the_start_is_typed_like_any_other_failure() -> None:
    handler = Recorder(_error(429, "rate_limit_error", "slow down"))

    with pytest.raises(LLMRateLimitError):
        _ = [chunk async for chunk in _client(handler).stream(_request())]


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ({"type": "overloaded_error", "message": f"Overloaded {KEY}"}, LLMProviderError),
        ({"type": "rate_limit_error", "message": "slow down"}, LLMRateLimitError),
        ({"type": "authentication_error", "message": "bad key"}, LLMAuthenticationError),
        (None, LLMProviderError),
    ],
)
async def test_an_error_inside_an_open_stream_is_typed_too(
    error: dict[str, str] | None, expected: type
) -> None:
    frames = _sse(
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hel"}},
        {"type": "error", "error": error},
    )
    received: list[str] = []

    with pytest.raises(expected) as raised:
        async for chunk in _client(Recorder(httpx.Response(200, text=frames))).stream(_request()):
            received.append(chunk.text)

    assert received == ["Hel"]
    assert KEY not in str(raised.value)


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.ConnectError("no route"), LLMNetworkError),
        (httpx.ReadTimeout("slow"), LLMTimeoutError),
    ],
)
async def test_a_stream_that_cannot_connect_is_typed(failure: Exception, expected: type) -> None:
    with pytest.raises(expected):
        _ = [chunk async for chunk in _client(Recorder(failure)).stream(_request())]


# ---------------------------------------------------------------- model list


async def test_the_model_list_is_read_from_the_models_endpoint() -> None:
    handler = Recorder(
        httpx.Response(
            200,
            json={
                "data": [{"id": "model-a"}, {"id": "model-b"}, {"no": "id"}, "x"],
                "has_more": False,
            },
        )
    )

    assert await _client(handler).list_models() == ("model-a", "model-b")

    sent = handler.requests[0]
    assert sent.method == "GET"
    assert sent.url.path == "/v1/models"
    assert sent.headers["x-api-key"] == KEY


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, text="not found"),
        httpx.Response(405),
        httpx.Response(501),
        httpx.Response(200, json={"models": []}),
    ],
)
async def test_an_endpoint_without_a_model_list_says_so(response: httpx.Response) -> None:
    with pytest.raises(ModelListUnavailable):
        await _client(Recorder(response)).list_models()


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (_error(401, "authentication_error", "bad key"), LLMAuthenticationError),
        (httpx.ConnectError("no route"), LLMNetworkError),
    ],
)
async def test_a_failed_model_list_is_typed(
    response: httpx.Response | Exception, expected: type
) -> None:
    with pytest.raises(expected):
        await _client(Recorder(response)).list_models()


# ---------------------------------------------------------------- how a stream ends


def _stream_of(*events: dict[str, Any] | str) -> Recorder:
    return Recorder(httpx.Response(200, text=_sse(*events)))


def _text(text: str) -> dict[str, Any]:
    return {
        "type": "content_block_delta",
        "index": 0,
        "delta": {"type": "text_delta", "text": text},
    }


def _finish(stop_reason: str, **delta: Any) -> list[dict[str, Any]]:
    return [
        {
            "type": "message_delta",
            "delta": {"stop_reason": stop_reason, **delta},
            "usage": {"output_tokens": 2},
        },
        {"type": "message_stop"},
    ]


@pytest.mark.parametrize(
    ("said", "mapped"),
    [
        ("end_turn", "end_turn"),
        ("max_tokens", "length"),
        ("model_context_window_exceeded", "length"),
        ("stop_sequence", "stop_sequence"),
    ],
)
async def test_the_last_chunk_of_a_stream_carries_the_stop_reason_as_complete_maps_it(
    said: str, mapped: str
) -> None:
    streamed = _stream_of(
        {"type": "message_start", "message": {"usage": {"input_tokens": 3}}},
        _text("Hel"),
        *_finish(said),
    )
    whole = _answering(ANSWER | {"stop_reason": said})

    chunks = [chunk async for chunk in _client(streamed).stream(_request())]

    assert (
        chunks[-1].stop_reason == mapped == (await _client(whole).complete(_request())).stop_reason
    )
    assert chunks[-1].usage == TokenUsage(input_tokens=3, output_tokens=2)
    assert all(chunk.stop_reason is None for chunk in chunks[:-1])


async def test_a_refusal_in_a_stream_is_surfaced_as_a_refusal_is_when_not_streamed() -> None:
    says = "I can't help with that."
    details = {"stop_details": {"type": "refusal", "explanation": says}}
    streamed = _stream_of(*_finish("refusal", **details))
    whole = _answering(ANSWER | {"stop_reason": "refusal"} | details)

    last = [chunk async for chunk in _client(streamed).stream(_request())][-1]

    assert (last.stop_reason, last.refusal) == ("refusal", says)
    assert (await _client(whole).complete(_request())).refusal == says


async def test_a_refusal_with_no_explanation_is_still_a_refusal_in_a_stream() -> None:
    last = [chunk async for chunk in _client(_stream_of(*_finish("refusal"))).stream(_request())][
        -1
    ]

    assert last.refusal == "the model declined to answer"


@pytest.mark.parametrize(
    "events",
    [
        [],
        [_text("Hel")],
        [_text("Hel"), _finish("end_turn")[0]],
    ],
    ids=["nothing", "text only", "no message_stop"],
)
async def test_a_stream_that_closes_before_message_stop_is_a_network_failure(
    events: list[dict[str, Any]],
) -> None:
    received: list[str] = []

    with pytest.raises(LLMNetworkError, match="ended before it was complete") as raised:
        async for chunk in _client(_stream_of(*events)).stream(_request()):
            received.append(chunk.text)

    assert raised.value.retryable is True
    assert received == ["Hel"] if events else received == []
