"""The Ollama adapter, asserted against what it actually sends."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from groundscribe.llm.adapters.ollama import DEFAULT_KEEP_ALIVE, DEFAULT_NUM_CTX, OllamaClient
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMContextOverflow,
    LLMNetworkError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import LLMRequest, RuntimeConfig
from groundscribe.provenance.schemas import Message, TokenUsage

BASE_URL = "http://localhost:11434"

ANSWER = {
    "model": "example-model",
    "message": {"content": '{"ok": true}'},
    "done_reason": "stop",
    "prompt_eval_count": 9,
    "eval_count": 4,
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


def _client(handler: Recorder, **kwargs: Any) -> OllamaClient:
    return OllamaClient(
        model="example-model",
        base_url=BASE_URL,
        transport=httpx.MockTransport(handler),
        **kwargs,
    )


def _runtime(**settings: Any) -> RuntimeConfig:
    return RuntimeConfig(provider="ollama", model="example-model", **settings)


def _request(**fields: Any) -> LLMRequest:
    return LLMRequest(call_key="call", messages=(Message(role="user", content="hi"),), **fields)


def test_nothing_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://elsewhere.example.com:11434")

    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.com:3128")

    client = OllamaClient(model="example-model", base_url=BASE_URL)

    http = client._client()
    assert http.trust_env is False
    assert http.follow_redirects is False
    assert http._mounts == {}
    assert client._base_url == BASE_URL
    assert client.metadata.provider == "ollama"
    assert client.retry_policy.max_attempts == 3


async def test_the_address_given_is_the_one_called() -> None:
    handler = Recorder(httpx.Response(200, json=ANSWER))

    await _client(handler).complete(_request())

    assert str(handler.requests[0].url) == f"{BASE_URL}/api/chat"
    assert "authorization" not in handler.requests[0].headers


def test_a_bare_request_sends_the_default_context_window_and_no_other_option() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))

    payload = client.build_payload(LLMRequest(call_key="call", prompt="hello"))

    assert payload == {
        "model": "example-model",
        "messages": [{"role": "user", "content": "hello"}],
        "stream": False,
        "keep_alive": DEFAULT_KEEP_ALIVE,
        "options": {"num_ctx": DEFAULT_NUM_CTX},
    }


def test_the_default_context_window_is_sixteen_thousand_tokens() -> None:
    assert DEFAULT_NUM_CTX == 16384


def test_a_target_with_no_context_window_gets_the_default_and_one_that_names_one_keeps_it() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))

    unnamed = client.build_payload(_request(runtime=_runtime(temperature=0.2)))
    named = client.build_payload(_request(runtime=_runtime(context_window=8192)))

    assert unnamed["options"] == {"temperature": 0.2, "num_ctx": DEFAULT_NUM_CTX}
    assert named["options"] == {"num_ctx": 8192}


def test_only_the_settings_the_request_names_are_sent() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)), keep_alive="1m")

    payload = client.build_payload(
        _request(
            runtime=_runtime(
                temperature=0.2,
                top_p=0.9,
                seed=7,
                max_output_tokens=256,
                context_window=8192,
                stop_sequences=("END",),
                structured_output_mode=StructuredOutputMode.NONE,
            )
        )
    )

    assert payload["keep_alive"] == "1m"
    assert payload["think"] is False
    assert "format" not in payload
    assert payload["options"] == {
        "temperature": 0.2,
        "top_p": 0.9,
        "seed": 7,
        "num_predict": 256,
        "num_ctx": 8192,
        "stop": ["END"],
    }


def test_the_structured_output_mode_comes_from_the_request() -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))
    schema = {"type": "object"}

    def constraint(mode: StructuredOutputMode, **fields: Any) -> Any:
        request = _request(runtime=_runtime(structured_output_mode=mode), **fields)
        return client.build_payload(request).get("format")

    assert constraint(StructuredOutputMode.NATIVE_SCHEMA, output_schema=schema) == schema
    assert constraint(StructuredOutputMode.NATIVE_SCHEMA) == "json"
    assert constraint(StructuredOutputMode.JSON_MODE, output_schema=schema) == "json"
    assert constraint(StructuredOutputMode.PROMPTED, output_schema=schema) is None


@pytest.mark.parametrize(
    ("effort", "think"),
    [(None, False), ("off", False), ("none", False), ("on", True), ("High", "high")],
)
def test_thinking_is_off_unless_an_effort_is_named(effort: str | None, think: object) -> None:
    client = _client(Recorder(httpx.Response(200, json=ANSWER)))

    payload = client.build_payload(_request(runtime=_runtime(reasoning_effort=effort)))

    assert payload["think"] == think


async def test_the_answer_is_returned_as_text_with_its_usage() -> None:
    response = await _client(Recorder(httpx.Response(200, json=ANSWER))).complete(_request())

    assert response.text == '{"ok": true}'
    assert response.stop_reason == "stop"
    assert response.usage == TokenUsage(input_tokens=9, output_tokens=4)


def test_there_is_no_default_endpoint() -> None:
    with pytest.raises(TypeError, match="base_url"):
        OllamaClient(model="example-model")  # type: ignore[call-arg]


async def test_truncation_survives() -> None:
    body = {"done_reason": "length", "message": {"content": ""}}

    response = await _client(Recorder(httpx.Response(200, json=body))).complete(_request())

    assert response.truncated is True
    assert response.text == ""


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"message": None},
        {"message": "text"},
        {"message": {"content": "x"}, "eval_count": "lots"},
        {"message": {"content": "x"}, "prompt_eval_count": [1]},
    ],
)
async def test_a_malformed_answer_is_a_provider_error(body: dict[str, Any]) -> None:
    with pytest.raises(LLMProviderError, match="not a chat reply"):
        await _client(Recorder(httpx.Response(200, json=body))).complete(_request())


async def test_an_error_body_under_a_200_is_a_failure() -> None:
    answer = httpx.Response(200, json={"error": "model runner has stopped"})

    with pytest.raises(LLMProviderError, match="model runner has stopped"):
        await _client(Recorder(answer)).complete(_request())


async def test_a_malformed_stream_frame_is_a_provider_error() -> None:
    frames = '{"message": "text"}\n'

    with pytest.raises(LLMProviderError, match="not a chat reply"):
        _ = [
            c async for c in _client(Recorder(httpx.Response(200, text=frames))).stream(_request())
        ]


@pytest.mark.parametrize(
    ("response", "expected", "mentions"),
    [
        (httpx.Response(429, json={"error": "slow down"}), LLMRateLimitError, "slow down"),
        (httpx.Response(404, json={"error": "not found"}), LLMProviderError, "ollama pull"),
        (httpx.Response(500, text="exploded"), LLMProviderError, "exploded"),
        (httpx.Response(500, json=["odd"]), LLMProviderError, "odd"),
        (httpx.ReadTimeout("too slow"), LLMTimeoutError, "timed out"),
        (httpx.ConnectError("refused"), LLMNetworkError, BASE_URL),
    ],
)
async def test_failures_are_typed_and_say_what_to_do(
    response: httpx.Response | Exception, expected: type, mentions: str
) -> None:
    with pytest.raises(expected, match=mentions):
        await _client(Recorder(response)).complete(_request())


async def test_streaming_yields_text_then_usage() -> None:
    frames = "\n".join(
        [
            '{"message": {"content": "Hel"}}',
            "",
            "{not json",
            '{"message": {"content": "lo"}}',
            '{"message": {}}',
            '{"done": true, "prompt_eval_count": 3, "eval_count": 2}',
        ]
    )
    handler = Recorder(httpx.Response(200, text=frames))

    chunks = [chunk async for chunk in _client(handler).stream(_request())]

    assert "".join(chunk.text for chunk in chunks) == "Hello"
    assert chunks[-1].usage == TokenUsage(input_tokens=3, output_tokens=2)
    assert handler.body["stream"] is True


async def test_a_failed_stream_is_typed_like_any_other_failure() -> None:
    handler = Recorder(httpx.Response(404, json={"error": "not found"}))

    with pytest.raises(LLMProviderError):
        _ = [chunk async for chunk in _client(handler).stream(_request())]


# ---------------------------------------------------------------- a prompt that did not fit


@pytest.mark.parametrize("filled", [DEFAULT_NUM_CTX, DEFAULT_NUM_CTX + 500])
async def test_an_answer_to_a_prompt_that_filled_the_window_is_refused_and_not_retried(
    filled: int,
) -> None:
    handler = Recorder(httpx.Response(200, json=ANSWER | {"prompt_eval_count": filled}))

    with pytest.raises(LLMContextOverflow) as raised:
        await _client(handler).complete(_request(runtime=_runtime()))

    assert str(raised.value) == "The prompt did not fit the model's context window."
    assert raised.value.retryable is False
    assert handler.body["options"]["num_ctx"] == DEFAULT_NUM_CTX


async def test_a_prompt_that_stays_under_the_window_is_answered() -> None:
    handler = Recorder(
        httpx.Response(200, json=ANSWER | {"prompt_eval_count": DEFAULT_NUM_CTX - 1})
    )

    answer = await _client(handler).complete(_request(runtime=_runtime()))

    assert answer.text == '{"ok": true}'


async def test_the_window_a_target_names_is_the_one_a_prompt_is_judged_against() -> None:
    handler = Recorder(httpx.Response(200, json=ANSWER | {"prompt_eval_count": 8192}))

    with pytest.raises(LLMContextOverflow):
        await _client(handler).complete(_request(runtime=_runtime(context_window=8192)))


async def test_a_stream_whose_prompt_filled_the_window_fails_when_it_reports_it() -> None:
    streamed = _ndjson(
        {"message": {"content": "Hel"}},
        {"done": True, "prompt_eval_count": DEFAULT_NUM_CTX, "eval_count": 2},
    )

    with pytest.raises(LLMContextOverflow):
        _ = [chunk async for chunk in _client(streamed).stream(_request(runtime=_runtime()))]


# ---------------------------------------------------------------- how a stream ends


def _ndjson(*frames: dict[str, Any]) -> Recorder:
    return Recorder(httpx.Response(200, text="\n".join(json.dumps(frame) for frame in frames)))


@pytest.mark.parametrize("reason", ["stop", "length", "load"])
async def test_the_last_chunk_of_a_stream_carries_done_reason_as_complete_does(
    reason: str,
) -> None:
    streamed = _ndjson(
        {"message": {"content": "Hel"}},
        {"done": True, "done_reason": reason, "prompt_eval_count": 3, "eval_count": 2},
    )
    whole = Recorder(httpx.Response(200, json=ANSWER | {"done_reason": reason}))

    chunks = [chunk async for chunk in _client(streamed).stream(_request())]

    assert (
        chunks[-1].stop_reason == reason == (await _client(whole).complete(_request())).stop_reason
    )
    assert chunks[-1].usage == TokenUsage(input_tokens=3, output_tokens=2)
    assert all(chunk.stop_reason is None for chunk in chunks[:-1])


@pytest.mark.parametrize(
    "frames",
    [(), ({"message": {"content": "Hel"}},)],
    ids=["nothing", "no done frame"],
)
async def test_a_stream_that_closes_before_the_done_frame_is_a_network_failure(
    frames: tuple[dict[str, Any], ...],
) -> None:
    with pytest.raises(LLMNetworkError, match="ended before it was complete") as raised:
        _ = [chunk async for chunk in _client(_ndjson(*frames)).stream(_request())]

    assert raised.value.retryable is True
