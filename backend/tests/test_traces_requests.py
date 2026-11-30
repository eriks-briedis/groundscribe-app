"""What a stored request and response look like, whichever API type the call was made in.

The request is stored as the generator built it, before an adapter turns it into a body
for its endpoint, so the shape of what a person reads does not depend on the API type.
Each call here goes through the real client of its type, against a scripted endpoint
that answers in that type's own words.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from connection_helpers import BASE_URL, KEY
from groundscribe.db import TransactionFactory
from groundscribe.llm.endpoint import EndpointPolicy
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.target import ModelTarget
from groundscribe.provenance.traces import Traces, TraceScope
from llm_helpers import VALID, Assessment, Harness, build_harness

ANSWERING: dict[ApiType, Callable[[str], dict[str, Any]]] = {
    ApiType.OPENAI_COMPATIBLE: lambda text: {
        "choices": [{"message": {"content": text}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7},
    },
    ApiType.ANTHROPIC: lambda text: {
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": 11, "output_tokens": 7},
    },
    ApiType.OLLAMA: lambda text: {
        "message": {"role": "assistant", "content": text},
        "done": True,
        "done_reason": "stop",
        "prompt_eval_count": 11,
        "eval_count": 7,
    },
}

#: Every field of a stored request, and nothing else.
REQUEST_FIELDS = {
    "template_id",
    "template_version",
    "rendered_prompt",
    "template_variables",
    "messages",
    "output_schema",
    "output_schema_version",
    "provider_config",
    "redacted",
}


@pytest.fixture
def harness(transaction: TransactionFactory, tmp_path: Path) -> Harness:
    return build_harness(transaction, tmp_path)


def _target(harness: Harness, api_type: ApiType, text: str) -> ModelTarget:
    """The real client of ``api_type`` as a target, answering ``text`` in its dialect."""

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=ANSWERING[api_type](text))

    client = build_client(
        api_type,
        base_url=BASE_URL,
        model="example-model",
        api_key=KEY,
        transport=httpx.MockTransport(answer),
        endpoints=EndpointPolicy.ANY,
    )
    return harness.target(client=client, api_type=api_type.value, model="example-model")


@pytest.mark.parametrize("api_type", ApiType)
async def test_a_structured_call_is_stored_with_the_same_request_whichever_the_api_type(
    harness: Harness, api_type: ApiType
) -> None:
    await harness.generator.generate(
        harness.operation,
        _target(harness, api_type, json.dumps(VALID)),
        template_id="summarise",
        variables={"claim": "6 of 10 tests passed"},
        schema=Assessment,
    )

    with harness.transaction() as session:
        traces = Traces(session, harness.blobs, TraceScope("u1", "p1"))
        summary = traces.operation(harness.operation.id)
        (call,) = traces.calls(summary.operation)
        stored = traces.payloads(call.invocation)

    assert (call.invocation.api_type, call.invocation.model) == (api_type.value, "example-model")
    assert (call.invocation.input_tokens, call.invocation.output_tokens) == (11, 7)
    assert (summary.call_count, summary.input_tokens, summary.output_tokens) == (1, 11, 7)
    assert stored.request is not None and not stored.request.truncated
    request = stored.request.value
    assert set(request) == REQUEST_FIELDS
    assert request["template_id"] == "summarise" and request["redacted"] is True
    assert request["template_variables"] == {"claim": "6 of 10 tests passed"}
    assert request["messages"] == [
        {"role": "system", "content": "You assess claims."},
        {"role": "user", "content": "Assess this claim: 6 of 10 tests passed"},
    ]
    assert request["rendered_prompt"] == "Assess this claim: 6 of 10 tests passed"
    assert request["output_schema"]["title"] == "Assessment"
    assert request["provider_config"]["provider"] == api_type.value
    assert request["provider_config"]["model"] == "example-model"
    assert stored.raw_response is not None and stored.parsed_response is not None
    assert stored.raw_response.value == json.dumps(VALID)
    assert stored.parsed_response.value == VALID
    assert KEY not in json.dumps([request, stored.raw_response.value])


@pytest.mark.parametrize("api_type", ApiType)
async def test_a_call_for_prose_is_stored_with_its_text_and_no_parsed_response(
    harness: Harness, api_type: ApiType
) -> None:
    await harness.generator.generate_text(
        harness.operation,
        _target(harness, api_type, "A short summary."),
        template_id="summarise",
        variables={"claim": "x"},
    )

    with harness.transaction() as session:
        traces = Traces(session, harness.blobs, TraceScope("u1", "p1"))
        (call,) = traces.calls(traces.operation(harness.operation.id).operation)
        stored = traces.payloads(call.invocation)
    assert stored.request is not None and set(stored.request.value) == REQUEST_FIELDS
    assert stored.request.value["output_schema"] is None
    assert stored.raw_response is not None and stored.raw_response.value == "A short summary."
    assert stored.parsed_response is None
