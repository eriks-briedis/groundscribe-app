"""The fake client: scripted, deterministic, and recording."""

from __future__ import annotations

import pytest

from groundscribe.llm.errors import (
    LLMError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.fake import (
    FakeLLMClient,
    InjectableFailure,
    InjectedFailureError,
    LLMScriptError,
)
from groundscribe.llm.protocol import LLMRequest, TokenUsage


def _request(key: str = "call") -> LLMRequest:
    return LLMRequest(call_key=key, prompt="hello")


async def test_scripted_responses_come_back_in_order() -> None:
    client = FakeLLMClient()
    client.script_response("call", {"n": 1})
    client.script_text("call", "not json", usage=TokenUsage(input_tokens=3, output_tokens=2))

    first = await client.complete(_request())
    second = await client.complete(_request())

    assert first.output == {"n": 1}
    assert first.raw_text == '{"n":1}'
    assert second.raw_text == "not json"
    assert second.usage.total_tokens == 5


async def test_identical_scripting_yields_identical_outputs() -> None:
    outputs = []
    for _ in range(2):
        client = FakeLLMClient()
        client.script_response("call", {"n": 1})
        outputs.append(await client.complete(_request()))
    assert outputs[0] == outputs[1]


async def test_keys_are_scripted_independently() -> None:
    client = FakeLLMClient()
    client.script_response("a", {"from": "a"})
    client.script_response("b", {"from": "b"})

    assert (await client.complete(_request("b"))).output == {"from": "b"}
    assert (await client.complete(_request("a"))).output == {"from": "a"}


async def test_an_unscripted_call_is_a_test_error_not_a_provider_error() -> None:
    client = FakeLLMClient()

    with pytest.raises(LLMScriptError) as raised:
        await client.complete(_request())

    assert not isinstance(raised.value, LLMError)


@pytest.mark.parametrize(
    ("failure", "production_error"),
    [
        (InjectableFailure.TIMEOUT, LLMTimeoutError),
        (InjectableFailure.RATE_LIMIT, LLMRateLimitError),
        (InjectableFailure.PROVIDER_ERROR, LLMProviderError),
        (InjectableFailure.SCHEMA_REJECTED, LLMSchemaRejected),
    ],
)
async def test_injected_failures_raise_the_production_error(
    failure: InjectableFailure, production_error: type[LLMError]
) -> None:
    client = FakeLLMClient()
    client.script_failure("call", failure)

    with pytest.raises(production_error) as raised:
        await client.complete(_request())

    assert isinstance(raised.value, InjectedFailureError)
    assert raised.value.failure is failure


async def test_refusals_and_truncations_are_responses() -> None:
    client = FakeLLMClient()
    client.script_refusal("call", "cannot help with that")
    client.script_truncated("call", '{"half":')

    refused = await client.complete(_request())
    cut_off = await client.complete(_request())

    assert refused.refusal == "cannot help with that"
    assert cut_off.truncated is True


async def test_every_request_is_kept_including_failed_ones() -> None:
    client = FakeLLMClient()
    assert client.last_request is None
    client.script_failure("call", InjectableFailure.TIMEOUT)
    client.script_response("call", {})

    with pytest.raises(LLMTimeoutError):
        await client.complete(_request())
    await client.complete(_request())

    assert len(client.received_requests) == 2
    assert client.last_request == _request()


async def test_streaming_yields_the_text_then_the_usage() -> None:
    client = FakeLLMClient()
    client.script_text("call", "streamed", usage=TokenUsage(input_tokens=1, output_tokens=1))

    chunks = [chunk async for chunk in client.stream(_request())]

    assert [chunk.text for chunk in chunks] == ["streamed", ""]
    assert chunks[-1].usage == TokenUsage(input_tokens=1, output_tokens=1)
    assert chunks[-1].stop_reason is None
