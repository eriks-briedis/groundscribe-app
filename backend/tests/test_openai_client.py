"""The Chat Completions adapter, asserted against what it actually sends."""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, Field

from groundscribe.llm.adapters.openai import (
    OpenAIClient,
    schema_rejected,
    strict_schema,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMNetworkError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import LLMRequest, RuntimeConfig
from groundscribe.provenance.schemas import Message, TokenUsage

BASE_URL = "https://api.example.com/v1"
KEY = "sk-test-0123456789abcdef"

ANSWER = {
    "model": "example-model",
    "choices": [{"message": {"content": '{"ok": true}'}, "finish_reason": "stop"}],
    "usage": {
        "prompt_tokens": 12,
        "completion_tokens": 5,
        "prompt_tokens_details": {"cached_tokens": 4},
        "completion_tokens_details": {"reasoning_tokens": 2},
    },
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


def _client(handler: Recorder, *, api_key: str | None = KEY, **kwargs: Any) -> OpenAIClient:
    return OpenAIClient(
        model="example-model",
        base_url=BASE_URL,
        api_key=api_key,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _runtime(**settings: Any) -> RuntimeConfig:
    return RuntimeConfig(provider="openai", model="example-model", **settings)


def _request(**fields: Any) -> LLMRequest:
    return LLMRequest(call_key="call", messages=(Message(role="user", content="hi"),), **fields)


# ---------------------------------------------------------------- configuration


def test_nothing_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-from-the-environment")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://elsewhere.example.com/v1")

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent/ca.pem")

    client = OpenAIClient(model="example-model", base_url=BASE_URL)

    assert client._base_url == BASE_URL
    assert "authorization" not in client._headers()
    http = client._client()
    assert http.trust_env is False
    assert http.follow_redirects is False
    assert http._mounts == {}


def test_there_is_no_default_endpoint() -> None:
    with pytest.raises(TypeError, match="base_url"):
        OpenAIClient(model="example-model")  # type: ignore[call-arg]


async def test_the_key_and_address_given_are_the_ones_used() -> None:
    handler = Recorder(httpx.Response(200, json=ANSWER))

    await _client(handler, organization="org-1").complete(_request())

    sent = handler.requests[0]
    assert str(sent.url) == f"{BASE_URL}/chat/completions"
    assert sent.headers["authorization"] == f"Bearer {KEY}"
    assert sent.headers["openai-organization"] == "org-1"


@pytest.mark.parametrize("api_key", [None, "", "   "])
async def test_without_a_key_no_authorization_header_is_sent(api_key: str | None) -> None:
    handler = Recorder(httpx.Response(200, json=ANSWER))

    await _client(handler, api_key=api_key).complete(_request())

    assert "authorization" not in handler.requests[0].headers


def test_metadata_names_the_model_and_the_client_build() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)), model_revision="r1")

    assert client.metadata.provider == "openai"
    assert client.metadata.model == "example-model"
    assert client.metadata.model_revision == "r1"
    assert client.retry_policy.max_attempts == 3


# ---------------------------------------------------------------- the payload


def test_a_bare_request_sends_only_model_and_messages() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))

    payload = client.build_payload(LLMRequest(call_key="call", prompt="hello"))

    assert payload == {
        "model": "example-model",
        "messages": [{"role": "user", "content": "hello"}],
    }


def test_only_the_settings_the_request_names_are_sent() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))

    payload = client.build_payload(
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
        "messages": [{"role": "user", "content": "hi"}],
        "temperature": 0.2,
        "top_p": 0.9,
        "seed": 7,
        "max_completion_tokens": 256,
        "stop": ["END"],
        "reasoning_effort": "low",
    }


def test_the_structured_output_mode_comes_from_the_request() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}

    def response_format(mode: StructuredOutputMode, **fields: Any) -> Any:
        request = _request(runtime=_runtime(structured_output_mode=mode), **fields)
        return client.build_payload(request).get("response_format")

    native = response_format(
        StructuredOutputMode.NATIVE_SCHEMA, output_schema=schema, schema_name="Answer"
    )
    assert native["type"] == "json_schema"
    assert native["json_schema"]["name"] == "Answer"
    assert native["json_schema"]["strict"] is True
    assert native["json_schema"]["schema"]["required"] == ["ok"]

    assert response_format(StructuredOutputMode.NATIVE_SCHEMA) == {"type": "json_object"}
    assert response_format(StructuredOutputMode.JSON_MODE, output_schema=schema) == {
        "type": "json_object"
    }
    assert response_format(StructuredOutputMode.PROMPTED, output_schema=schema) is None
    assert response_format(StructuredOutputMode.NONE) is None


# ---------------------------------------------------------------- the answer


async def test_the_answer_is_returned_as_text_with_its_usage() -> None:
    response = await _client(Recorder(httpx.Response(200, json=ANSWER))).complete(_request())

    assert response.text == '{"ok": true}'
    assert response.output == {}
    assert response.stop_reason == "stop"
    assert response.usage == TokenUsage(
        input_tokens=12, output_tokens=5, cached_input_tokens=4, reasoning_tokens=2
    )


async def test_unreported_usage_detail_stays_unknown() -> None:
    body = {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": 1}}

    response = await _client(Recorder(httpx.Response(200, json=body))).complete(_request())

    assert response.usage.cached_input_tokens is None
    assert response.usage.reasoning_tokens is None


async def test_a_missing_usage_block_is_zero_tokens() -> None:
    body = {"choices": [{"message": {"content": "x"}}]}

    response = await _client(Recorder(httpx.Response(200, json=body))).complete(_request())

    assert response.usage == TokenUsage()


async def test_refusals_and_truncation_survive() -> None:
    body = {"choices": [{"finish_reason": "length", "message": {"refusal": "no"}}]}

    response = await _client(Recorder(httpx.Response(200, json=body))).complete(_request())

    assert response.refusal == "no"
    assert response.truncated is True
    assert response.text == ""


async def test_a_content_filter_stop_is_a_refusal_not_an_answer() -> None:
    body = {"choices": [{"finish_reason": "content_filter", "message": {"content": "Half a"}}]}

    response = await _client(Recorder(httpx.Response(200, json=body))).complete(_request())

    assert response.refusal == "the endpoint's content filter stopped the answer"
    assert response.stop_reason == "content_filter"


@pytest.mark.parametrize(
    "body",
    [
        {"choices": [None]},
        {"choices": []},
        {"choices": "nope"},
        {},
        {"choices": [{"message": "text"}]},
        {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": "many"}},
        {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": 1e400}},
        {
            "choices": [{"message": {"content": "x"}}],
            "usage": {"prompt_tokens": 1, "prompt_tokens_details": {"cached_tokens": [1]}},
        },
    ],
)
async def test_a_malformed_answer_is_a_provider_error(body: dict[str, Any]) -> None:
    answer = httpx.Response(200, content=json.dumps(body).encode())

    with pytest.raises(LLMProviderError, match="not a chat completion"):
        await _client(Recorder(answer)).complete(_request())


async def test_deeply_nested_json_from_the_endpoint_is_a_provider_error() -> None:
    answer = httpx.Response(200, content=b"[" * 100_000 + b"]" * 100_000)

    with pytest.raises(LLMProviderError, match="not a JSON object"):
        await _client(Recorder(answer)).complete(_request())


async def test_an_error_body_under_a_200_is_a_failure() -> None:
    answer = httpx.Response(200, json={"error": {"message": f"upstream said no to {KEY}"}})

    with pytest.raises(LLMProviderError, match="answered with an error") as raised:
        await _client(Recorder(answer)).complete(_request())

    assert KEY not in str(raised.value)


async def test_a_malformed_stream_frame_is_a_provider_error() -> None:
    frames = 'data: {"choices": [null]}\n'

    with pytest.raises(LLMProviderError, match="not a chat completion chunk"):
        _ = [
            c async for c in _client(Recorder(httpx.Response(200, text=frames))).stream(_request())
        ]


# ---------------------------------------------------------------- failures


@pytest.mark.parametrize(
    ("response", "expected"),
    [
        (httpx.Response(429, json={"error": {"message": "slow down"}}), LLMRateLimitError),
        (httpx.Response(500, text="upstream exploded"), LLMProviderError),
        (httpx.Response(400, json=["unexpected", "shape"]), LLMProviderError),
        (
            httpx.Response(400, json={"error": {"message": "Invalid schema for response_format"}}),
            LLMSchemaRejected,
        ),
        (httpx.ReadTimeout("too slow"), LLMTimeoutError),
        (httpx.ConnectError("no route"), LLMNetworkError),
    ],
)
async def test_failures_are_typed(response: httpx.Response | Exception, expected: type) -> None:
    with pytest.raises(expected):
        await _client(Recorder(response)).complete(_request())


async def test_the_key_is_scrubbed_from_anything_raised() -> None:
    echoed = httpx.Response(401, json={"error": {"message": f"bad key {KEY} supplied"}})

    with pytest.raises(LLMProviderError) as raised:
        await _client(Recorder(echoed)).complete(_request())

    assert KEY not in str(raised.value)
    assert "[REDACTED:api_key]" in str(raised.value)


async def test_a_transport_error_naming_the_key_is_scrubbed_too() -> None:
    with pytest.raises(LLMNetworkError) as raised:
        await _client(Recorder(httpx.ConnectError(f"failed with {KEY}"))).complete(_request())

    assert KEY not in str(raised.value)


def test_schema_rejection_is_read_off_the_message() -> None:
    assert schema_rejected("code: invalid_json_schema") is True
    assert schema_rejected("Invalid schema for response_format 'Answer'") is True
    assert schema_rejected("model not found") is False


# ---------------------------------------------------------------- streaming


async def test_streaming_yields_text_then_usage() -> None:
    frames = "\n".join(
        [
            ": keep-alive",
            'data: {"choices": [{"delta": {"content": "Hel"}}]}',
            'data: {"choices": [{"delta": {"content": "lo"}}]}',
            "data: {not json",
            'data: {"choices": [{"delta": {}}]}',
            'data: {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}',
            "data: [DONE]",
            "",
        ]
    )
    handler = Recorder(httpx.Response(200, text=frames))

    chunks = [chunk async for chunk in _client(handler).stream(_request())]

    assert "".join(chunk.text for chunk in chunks) == "Hello"
    assert chunks[-1].usage == TokenUsage(input_tokens=3, output_tokens=2)
    assert handler.body["stream"] is True
    assert handler.body["stream_options"] == {"include_usage": True}


async def test_a_failed_stream_is_typed_like_any_other_failure() -> None:
    handler = Recorder(httpx.Response(429, json={"error": {"message": "slow down"}}))

    with pytest.raises(LLMRateLimitError):
        _ = [chunk async for chunk in _client(handler).stream(_request())]


# ---------------------------------------------------------------- strict schemas


class Kind(StrEnum):
    FACT = "fact"
    OPINION = "opinion"


class Item(BaseModel):
    text: str = Field(min_length=1)
    kind: Kind = Kind.FACT
    tags: list[str] = Field(default_factory=list, max_length=5)


class Report(BaseModel):
    items: list[Item] = Field(min_length=1)
    counts: dict[Kind, int] = Field(default_factory=dict)
    notes: dict[str, str] = Field(default_factory=dict)


def _walk(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, dict):
        return [node, *(found for value in node.values() for found in _walk(value))]
    if isinstance(node, list):
        return [found for value in node for found in _walk(value)]
    return []


def test_strict_mode_requires_every_property_and_closes_every_object() -> None:
    strict = strict_schema(Report.model_json_schema())

    for node in _walk(strict):
        if isinstance(node.get("properties"), dict):
            assert node["required"] == sorted(node["properties"])
            assert node["additionalProperties"] is False


def test_strict_mode_drops_content_constraints() -> None:
    strict = json.dumps(strict_schema(Report.model_json_schema()))

    for keyword in ("minLength", "minItems", "maxItems", "default"):
        assert f'"{keyword}"' not in strict


def test_an_enum_keyed_mapping_becomes_its_own_keys() -> None:
    counts = strict_schema(Report.model_json_schema())["properties"]["counts"]

    assert sorted(counts["properties"]) == ["fact", "opinion"]
    assert counts["additionalProperties"] is False
    assert "propertyNames" not in counts


def test_an_open_mapping_is_left_open() -> None:
    notes = strict_schema(Report.model_json_schema())["properties"]["notes"]

    assert "properties" not in notes
    assert notes["additionalProperties"] == {"type": "string"}


class Citation(BaseModel):
    """Fields that share their names with JSON Schema keywords."""

    format: str
    pattern: str = Field(min_length=1)
    default: str = "none"
    enum: list[str] = Field(default_factory=list)


def test_a_property_named_like_a_keyword_is_still_a_property() -> None:
    strict = strict_schema(Citation.model_json_schema())

    assert sorted(strict["properties"]) == ["default", "enum", "format", "pattern"]
    assert strict["required"] == ["default", "enum", "format", "pattern"]
    # The keywords of those names are still stripped one level down.
    assert strict["properties"]["pattern"] == {"title": "Pattern", "type": "string"}
    assert "default" not in strict["properties"]["default"]


def test_a_definition_named_like_a_keyword_is_kept_and_enum_values_are_data() -> None:
    schema = {
        "$defs": {"format": {"type": "string", "minLength": 2, "enum": ["a", {"format": "x"}]}},
        "type": "object",
        "properties": {"kind": {"$ref": "#/$defs/format"}, "fixed": {"const": {"default": 1}}},
    }

    strict = strict_schema(schema)

    assert strict["$defs"]["format"] == {"type": "string", "enum": ["a", {"format": "x"}]}
    assert strict["properties"]["fixed"] == {"const": {"default": 1}}


def test_strict_schema_leaves_non_schemas_alone() -> None:
    assert strict_schema("text") == "text"
    assert strict_schema({"propertyNames": {"pattern": "^a"}, "additionalProperties": {}}) == {
        "additionalProperties": {}
    }
    assert strict_schema(
        {"propertyNames": {"enum": [1, 2]}, "additionalProperties": {"type": "string"}}
    ) == {"additionalProperties": {"type": "string"}}


# ---------------------------------------------------------------- how a stream ends


def _frames(*frames: dict[str, Any], done: bool = True) -> Recorder:
    lines = [f"data: {json.dumps(frame)}" for frame in frames]
    return Recorder(
        httpx.Response(200, text="\n".join([*lines, *(["data: [DONE]"] if done else []), ""]))
    )


def _delta(**delta: Any) -> dict[str, Any]:
    return {"choices": [{"delta": delta}]}


def _finish(reason: str) -> dict[str, Any]:
    return {"choices": [{"delta": {}, "finish_reason": reason}]}


USAGE = {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2}}


@pytest.mark.parametrize("reason", ["stop", "length", "tool_calls"])
async def test_the_last_chunk_of_a_stream_carries_the_finish_reason_as_complete_does(
    reason: str,
) -> None:
    handler = _frames(_delta(content="Hel"), _finish(reason), USAGE)
    whole = Recorder(
        httpx.Response(
            200, json={"choices": [{"message": {"content": "x"}, "finish_reason": reason}]}
        )
    )

    chunks = [chunk async for chunk in _client(handler).stream(_request())]

    assert (
        chunks[-1].stop_reason == reason == (await _client(whole).complete(_request())).stop_reason
    )
    assert chunks[-1].usage == TokenUsage(input_tokens=3, output_tokens=2)
    assert "".join(chunk.text for chunk in chunks) == "Hel"


async def test_a_refusal_streamed_in_pieces_is_one_refusal() -> None:
    handler = _frames(_delta(refusal="I can't "), _delta(refusal="help."), _finish("stop"))

    last = [chunk async for chunk in _client(handler).stream(_request())][-1]

    assert (last.refusal, last.stop_reason) == ("I can't help.", "stop")


async def test_a_stream_stopped_by_the_content_filter_is_a_refusal_as_it_is_when_not_streamed() -> (
    None
):
    handler = _frames(_delta(content="Par"), _finish("content_filter"))

    last = [chunk async for chunk in _client(handler).stream(_request())][-1]

    assert last.refusal == "the endpoint's content filter stopped the answer"


@pytest.mark.parametrize(
    "frames",
    [(), (_delta(content="Hel"),)],
    ids=["nothing", "text only"],
)
async def test_a_stream_that_closes_with_neither_done_nor_a_finish_reason_is_a_network_failure(
    frames: tuple[dict[str, Any], ...],
) -> None:
    with pytest.raises(LLMNetworkError, match="ended before it was complete") as raised:
        _ = [chunk async for chunk in _client(_frames(*frames, done=False)).stream(_request())]

    assert raised.value.retryable is True


async def test_a_stream_that_closes_after_the_finish_reason_without_done_is_complete() -> None:
    handler = _frames(_delta(content="Hel"), _finish("stop"), done=False)

    chunks = [chunk async for chunk in _client(handler).stream(_request())]

    assert "".join(chunk.text for chunk in chunks) == "Hel"
    assert chunks[-1].stop_reason == "stop"
