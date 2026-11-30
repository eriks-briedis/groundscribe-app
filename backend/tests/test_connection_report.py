"""The connection test: what it asks, what it concludes, and what it never says."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy.orm import Session

from groundscribe.llm import connection_test as probe
from groundscribe.llm.capabilities import ALL_STRUCTURED_OUTPUT_MODES
from groundscribe.llm.connection_test import (
    MAX_MODEL_CALLS,
    PROBE_MAX_OUTPUT_TOKENS,
    CheckName,
    CheckStatus,
    ConnectionReport,
    ProbeTrace,
    StructuredAttemptOutcome,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
    ModelListUnavailable,
)
from groundscribe.llm.factory import build_client
from groundscribe.llm.protocol import (
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    StreamChunk,
)
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.storage.blob_store import BlobStore
from log_helpers import Captured

KEY = "sk-test-0123456789abcdef"
MODEL = "example-model"

COMPLETION = "connection_test.completion"
NATIVE = "connection_test.structured.native_schema"
JSON_MODE = "connection_test.structured.json_mode"
PROMPTED = "connection_test.structured.prompted"
STREAMING = "connection_test.streaming"

VALID = '{"answer": true, "confidence": "high"}'
PROSE = "Yes, seven is greater than three, and I am highly confident."

Single = LLMResponse | Exception | str
Outcome = Single | list[Single]

PAUSE = "The endpoint did not answer in time. Run the test again."


class Sleeps:
    """Stands in for the pause before a second try, and remembers how long each was."""

    def __init__(self) -> None:
        self.seconds: list[float] = []

    async def __call__(self, seconds: float) -> None:
        self.seconds.append(seconds)


class ScriptedClient:
    """A client whose every answer is decided up front, by call site.

    A string is a reply's text; an exception is raised. A call site with no
    script is a mistake in the test, and fails it.
    """

    def __init__(
        self,
        script: dict[str, Outcome],
        *,
        provider: str = "openai",
        models: Sequence[str] | Exception | list[Any] | None = None,
        modes: tuple[StructuredOutputMode, ...] | None = None,
        notes: tuple[str, ...] | None = None,
    ) -> None:
        self._script = script
        self._models = models
        self.requests: list[LLMRequest] = []
        self.list_calls = 0
        self._metadata = ProviderMetadata(provider=provider, model=MODEL)
        if modes is not None:
            self.structured_output_modes = modes
        if notes is not None:
            self.compatibility_notes = notes

    @property
    def metadata(self) -> ProviderMetadata:
        return self._metadata

    @property
    def retry_policy(self) -> RetryPolicy:
        return RetryPolicy()

    def _outcome(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        scripted = self._script[request.call_key]
        # One outcome per try, the last for every try after.
        outcome = (
            (scripted.pop(0) if len(scripted) > 1 else scripted[0])
            if isinstance(scripted, list)
            else scripted
        )
        if isinstance(outcome, Exception):
            raise outcome
        return LLMResponse(text=outcome) if isinstance(outcome, str) else outcome

    async def complete(self, request: LLMRequest) -> LLMResponse:
        return self._outcome(request)

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        response = self._outcome(request)
        for word in response.text.split(" "):
            yield StreamChunk(text=word)

    @property
    def keys(self) -> list[str]:
        return [request.call_key for request in self.requests]


class ListingClient(ScriptedClient):
    """A scripted client whose endpoint also offers a model list."""

    async def list_models(self) -> tuple[str, ...]:
        self.list_calls += 1
        outcome = self._models
        if isinstance(outcome, list):
            outcome = outcome.pop(0) if len(outcome) > 1 else outcome[0]
        if isinstance(outcome, Exception):
            raise outcome
        return tuple(outcome or ())


def _working(**overrides: Any) -> dict[str, Outcome]:
    script: dict[str, Outcome] = {
        COMPLETION: "ready",
        NATIVE: VALID,
        JSON_MODE: VALID,
        PROMPTED: VALID,
        STREAMING: "ready to go",
    }
    return script | overrides


async def _run(client: ScriptedClient, **kwargs: Any) -> ConnectionReport:
    report = await probe.test_connection(client, model=MODEL, **({"sleep": Sleeps()} | kwargs))
    # Holds for every run in this file: the bound, the shape, and the secret.
    assert report.model_calls == len(client.requests) <= MAX_MODEL_CALLS
    assert [check.name for check in report.checks] == list(CheckName)
    for check in report.checks:
        assert check.detail
        assert check.needed_for
        assert KEY not in check.detail
    assert KEY not in report.model_dump_json(exclude={"model_ids"})
    return report


def _statuses(report: ConnectionReport) -> dict[str, str]:
    return {check.name.value: check.status.value for check in report.checks}


# ---------------------------------------------------------------- recording the calls


class SlowOrBrokenRecorder(ProvenanceRecorder):
    """A recorder that writes nothing: it takes ``seconds`` on a clock the test holds, or fails."""

    def __init__(self, root: Path, *, now: list[float], seconds: float = 0.0, fails: bool = False):
        def never_opened() -> AbstractContextManager[Session]:
            raise AssertionError("nothing is written")

        super().__init__(never_opened, BlobStore(root))
        self.now = now
        self.seconds = seconds
        self.fails = fails
        self.attempts = 0

    def record_model_invocation(self, *args: Any, **kwargs: Any) -> ModelInvocation:
        self.attempts += 1
        self.now[0] += self.seconds
        if self.fails:
            raise RuntimeError(f"the database is locked, and the request said {KEY}")
        return ModelInvocation()


def _trace(recorder: ProvenanceRecorder) -> ProbeTrace:
    operation = Operation(id="operation-1", kind="test_connection", started_at=datetime.now(UTC))
    return ProbeTrace(recorder, operation, "openai_compatible")


async def test_a_record_that_cannot_be_written_changes_nothing_about_the_report(
    tmp_path: Path, captured: Captured
) -> None:
    recorder = SlowOrBrokenRecorder(tmp_path, now=[0.0], fails=True)
    unrecorded = await _run(ListingClient(_working(), models=(MODEL,)))

    report = await _run(ListingClient(_working(), models=(MODEL,)), trace=_trace(recorder))

    assert recorder.attempts == 3
    assert report.model_dump(exclude={"total_ms", "checks"}) == unrecorded.model_dump(
        exclude={"total_ms", "checks"}
    )
    assert [(c.name, c.status, c.detail) for c in report.checks] == [
        (c.name, c.status, c.detail) for c in unrecorded.checks
    ]
    lines = [
        line for line in captured.lines() if line["event"] == "connection_test.recording_failed"
    ]
    assert [(line["error_type"], line["operation_id"]) for line in lines] == [
        ("RuntimeError", "operation-1")
    ] * 3
    assert KEY not in json.dumps(lines) and "locked" not in json.dumps(lines)


async def test_the_time_a_record_takes_is_in_no_timing_of_the_report(tmp_path: Path) -> None:
    now = [0.0]
    recorder = SlowOrBrokenRecorder(tmp_path, now=now, seconds=10.0)

    report = await _run(
        ListingClient(_working(), models=(MODEL,)), trace=_trace(recorder), clock=lambda: now[0]
    )

    assert recorder.attempts == 3
    assert now[0] == 30.0
    assert report.total_ms == 0
    assert {check.duration_ms for check in report.checks} <= {0, None}


# ---------------------------------------------------------------- everything works


async def test_a_fully_working_endpoint_takes_three_model_calls() -> None:
    client = ListingClient(_working(), models=("other-model", MODEL))

    report = await _run(client)

    assert _statuses(report) == dict.fromkeys(
        ("reachable", "completion", "structured_output", "streaming", "model_list"), "works"
    )
    assert report.usable is True
    assert report.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA
    assert report.streaming is True
    assert report.model_ids == ("other-model", MODEL)
    assert "2 models" in report.check(CheckName.MODEL_LIST).detail
    assert "is in the list" in report.check(CheckName.MODEL_LIST).detail
    assert client.keys == [COMPLETION, NATIVE, STREAMING]
    assert client.list_calls == 1
    assert report.model == MODEL


async def test_the_most_a_test_can_cost_is_ten_model_calls() -> None:
    """Every call fails the first time in a way that passes, then answers as the row needs."""
    passing = LLMTimeoutError("slow")
    client = ListingClient(
        {
            COMPLETION: [passing, "ready"],
            NATIVE: [passing, LLMSchemaRejected("no")],
            JSON_MODE: [passing, PROSE],
            PROMPTED: [passing, PROSE],
            STREAMING: [passing, "ready to go"],
        }
    )

    report = await _run(client)

    assert MAX_MODEL_CALLS == 2 * (2 + len(ALL_STRUCTURED_OUTPUT_MODES)) == 10
    assert report.model_calls == 10
    assert client.keys == [
        key for key in (COMPLETION, NATIVE, JSON_MODE, PROMPTED, STREAMING) for _ in range(2)
    ]


async def test_a_working_endpoint_is_never_asked_twice() -> None:
    client = ScriptedClient(_working())
    sleeps = Sleeps()

    await _run(client, sleep=sleeps)

    assert client.keys == [COMPLETION, NATIVE, STREAMING]
    assert sleeps.seconds == []


async def test_every_probe_is_small_explicit_and_not_retried_by_the_client() -> None:
    client = ScriptedClient(_working())

    await _run(client, timeout_seconds=12.0)

    for request in client.requests:
        assert request.runtime is not None
        assert request.runtime.model == MODEL
        assert request.runtime.max_output_tokens == PROBE_MAX_OUTPUT_TOKENS
        assert request.runtime.timeout_seconds == 12.0
        assert request.runtime.retry_policy.max_attempts == 1
        assert request.runtime.temperature is None
        assert len(request.prompt) < 1500
        assert request.messages == ()


async def test_timings_come_from_the_clock_it_was_given() -> None:
    ticks = iter(range(0, 1000))

    report = await _run(
        ListingClient(_working(), models=(MODEL,)), clock=lambda: float(next(ticks))
    )

    assert report.total_ms > 0
    assert report.check(CheckName.REACHABLE).duration_ms == 1000
    assert all(check.duration_ms is not None for check in report.checks)


def test_the_function_is_not_mistaken_for_a_test() -> None:
    assert probe.test_connection.__test__ is False  # type: ignore[attr-defined]


# ---------------------------------------------------------------- reachable


@pytest.mark.parametrize(
    ("failure", "says"),
    [
        (LLMNetworkError(f"refused {KEY}", reason="connect"), "Nothing accepted the connection"),
        (LLMNetworkError("no such host", reason="dns"), "host name in the base URL"),
        (LLMNetworkError("bad cert", reason="tls"), "certificate"),
        (LLMAuthenticationError(f"bad key {KEY}", status_code=401), "rejected the API key"),
        (LLMAuthenticationError("forbidden", status_code=403), "HTTP 403"),
        (LLMNotFoundError("nothing here", status_code=404), "must include the version segment"),
        (LLMProviderError("moved", status_code=302), "redirect"),
        (LLMProviderError("a web page", status_code=200), "not as a model API"),
        (LLMProviderError("who knows"), "not in the form this API type expects"),
        (LLMError("who knows"), "not in the form this API type expects"),
    ],
)
async def test_an_endpoint_that_cannot_be_used_stops_the_test_at_the_first_call(
    failure: LLMError, says: str
) -> None:
    client = ListingClient({COMPLETION: failure}, models=(MODEL,))

    report = await _run(client)

    assert _statuses(report) == {
        "reachable": "failed",
        "completion": "skipped",
        "structured_output": "skipped",
        "streaming": "skipped",
        "model_list": "skipped",
    }
    assert says in report.check(CheckName.REACHABLE).detail
    assert "Not tested, because" in report.check(CheckName.STREAMING).detail
    assert report.usable is False
    assert report.structured_output_mode is None
    assert report.streaming is False
    assert report.model_calls == 1
    assert client.list_calls == 0


@pytest.mark.parametrize(
    ("provider", "hint"),
    [
        ("openai", "https://api.example.com/v1"),
        ("anthropic", "without /v1/messages"),
        ("ollama", "http://localhost:11434"),
        ("something-else", "path at the end of the base URL"),
    ],
)
async def test_a_wrong_base_url_gets_the_hint_for_its_api_type(provider: str, hint: str) -> None:
    client = ScriptedClient(
        {COMPLETION: LLMNotFoundError("nothing", status_code=404)}, provider=provider
    )

    report = await _run(client)

    detail = report.check(CheckName.REACHABLE).detail
    assert "base URL is probably wrong" in detail
    assert hint in detail


# ---------------------------------------------------------------- completion


@pytest.mark.parametrize(
    ("outcome", "says"),
    [
        (LLMModelNotFoundError(f"no model {KEY}", status_code=404), "does not know the model"),
        (LLMProviderError("bad request", status_code=400), "rejected a minimal chat request"),
        (LLMResponse(refusal="no"), "declined"),
        (LLMResponse(text="  ", stop_reason="length"), "whole test budget of 1024 tokens"),
        (LLMResponse(text=""), "empty reply"),
    ],
)
async def test_a_reachable_endpoint_whose_model_does_not_complete(
    outcome: Outcome, says: str
) -> None:
    client = ListingClient({COMPLETION: outcome}, models=("model-a",))

    report = await _run(client)

    assert _statuses(report) == {
        "reachable": "works",
        "completion": "failed",
        "structured_output": "skipped",
        "streaming": "skipped",
        "model_list": "works",
    }
    assert says in report.check(CheckName.COMPLETION).detail
    assert "plain completion did not work" in report.check(CheckName.STRUCTURED_OUTPUT).detail
    assert report.usable is False
    assert report.model_calls == 1
    # The list is still read: it is what tells the person which id to type.
    assert report.model_ids == ("model-a",)
    assert "is not in the list" in report.check(CheckName.MODEL_LIST).detail


# ---------------------------------------------------------------- structured output


async def test_the_schema_probe_does_not_ask_for_json_in_words() -> None:
    client = ScriptedClient(_working())

    await _run(client)

    native = client.requests[1]
    assert native.runtime is not None
    assert native.runtime.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA
    assert "json" not in native.prompt.lower()
    assert native.schema_name == "ConnectionProbe"
    assert native.output_schema is not None
    assert sorted(native.output_schema["properties"]) == ["answer", "confidence"]


async def test_a_schema_accepted_but_ignored_falls_back_to_prompted() -> None:
    client = ScriptedClient(_working(**{NATIVE: PROSE}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.PROMPTED
    assert report.usable is True
    assert [(a.mode.value, a.outcome.value) for a in report.structured_output_attempts] == [
        ("native_schema", "not_honoured"),
        ("prompted", "works"),
    ]
    # JSON mode rides in the same field the endpoint just ignored.
    assert JSON_MODE not in client.keys
    detail = report.check(CheckName.STRUCTURED_OUTPUT).detail
    assert detail.startswith("Works in prompted mode")
    assert "accepted a JSON schema but did not apply it" in detail
    assert report.check(CheckName.STRUCTURED_OUTPUT).status is CheckStatus.WORKS


async def test_a_rejected_schema_falls_back_to_json_mode() -> None:
    client = ScriptedClient(_working(**{NATIVE: LLMSchemaRejected(f"unsupported {KEY}")}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.JSON_MODE
    assert [a.outcome for a in report.structured_output_attempts] == [
        StructuredAttemptOutcome.SCHEMA_REJECTED,
        StructuredAttemptOutcome.WORKS,
    ]
    detail = report.check(CheckName.STRUCTURED_OUTPUT).detail
    assert detail.startswith("Works in JSON mode")
    assert "rejected a JSON schema" in detail
    json_request = client.requests[2]
    assert json_request.runtime is not None
    assert json_request.runtime.structured_output_mode is StructuredOutputMode.JSON_MODE
    assert "JSON" in json_request.prompt


async def test_a_schema_request_that_errors_falls_back_too() -> None:
    client = ScriptedClient(_working(**{NATIVE: LLMProviderError("boom", status_code=400)}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.JSON_MODE
    assert "A request with a JSON schema failed" in report.check(CheckName.STRUCTURED_OUTPUT).detail


@pytest.mark.parametrize(
    ("json_outcome", "says"),
    [
        (
            LLMProviderError("no response_format here", status_code=400),
            "A JSON-mode request failed",
        ),
        (LLMSchemaRejected("no"), "JSON mode was rejected"),
        ('{"answer": true, "confidence": "certain"}', "JSON mode did not return the requested"),
        (LLMResponse(text=VALID, refusal="no"), "JSON mode did not return the requested"),
    ],
)
async def test_only_prompted_works(json_outcome: Outcome, says: str) -> None:
    client = ScriptedClient(_working(**{NATIVE: LLMSchemaRejected("no"), JSON_MODE: json_outcome}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.PROMPTED
    assert report.usable is True
    detail = report.check(CheckName.STRUCTURED_OUTPUT).detail
    assert detail.startswith("Works in prompted mode")
    assert "rejected a JSON schema" in detail
    assert says in detail


async def test_the_prompted_probe_sends_the_generators_own_instructions() -> None:
    client = ScriptedClient(_working(**{NATIVE: PROSE}))

    await _run(client)

    prompted = client.requests[2]
    assert prompted.runtime is not None
    assert prompted.runtime.structured_output_mode is StructuredOutputMode.PROMPTED
    assert "Respond with a single JSON object named ConnectionProbe" in prompted.prompt
    assert '"confidence"' in prompted.prompt
    assert prompted.prompt.startswith("This is a connection test.")


async def test_a_fenced_reply_counts_as_the_generator_would_count_it() -> None:
    client = ScriptedClient(_working(**{NATIVE: PROSE, PROMPTED: f"```json\n{VALID}\n```"}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.PROMPTED


@pytest.mark.parametrize(
    "reply",
    [PROSE, "[true]", '{"answer": true}', '{"answer": true, "confidence": "high", "extra": 1}'],
)
async def test_no_mode_working_fails_the_check_and_the_connection(reply: str) -> None:
    client = ScriptedClient(
        _working(**{NATIVE: LLMSchemaRejected("no"), JSON_MODE: reply, PROMPTED: reply})
    )

    report = await _run(client)

    assert report.check(CheckName.STRUCTURED_OUTPUT).status is CheckStatus.FAILED
    assert "No structured-output mode" in report.check(CheckName.STRUCTURED_OUTPUT).detail
    assert report.structured_output_mode is None
    assert report.usable is False
    assert len(report.structured_output_attempts) == 3
    # Streaming is independent of it and is still tested.
    assert report.check(CheckName.STREAMING).status is CheckStatus.WORKS


async def test_a_dialect_without_json_mode_is_never_asked_for_it() -> None:
    client = ScriptedClient(
        _working(**{NATIVE: LLMSchemaRejected("no")}),
        modes=(StructuredOutputMode.PROMPTED, StructuredOutputMode.NATIVE_SCHEMA),
    )

    report = await _run(client)

    assert client.keys == [COMPLETION, NATIVE, PROMPTED, STREAMING]
    assert report.structured_output_mode is StructuredOutputMode.PROMPTED


async def test_a_client_that_declares_nothing_is_tried_in_every_mode() -> None:
    client = ScriptedClient(_working(**{NATIVE: LLMSchemaRejected("no"), JSON_MODE: PROSE}))

    report = await _run(client)

    assert tuple(a.mode for a in report.structured_output_attempts) == ALL_STRUCTURED_OUTPUT_MODES


# ---------------------------------------------------------------- streaming


@pytest.mark.parametrize(
    "outcome",
    [
        LLMProviderError(f"stream not supported {KEY}", status_code=400),
        LLMResponse(text=""),
    ],
)
async def test_streaming_unsupported_is_an_ordinary_result(outcome: Outcome) -> None:
    client = ScriptedClient(_working(**{STREAMING: outcome}))

    report = await _run(client)

    streaming = report.check(CheckName.STREAMING)
    assert streaming.status is CheckStatus.NOT_AVAILABLE
    assert "arrive in one piece" in streaming.detail
    assert report.streaming is False
    assert report.usable is True


async def test_a_stream_that_never_ends_is_cut_off_by_the_tests_own_timeout() -> None:
    class Trickling(ScriptedClient):
        async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
            self.requests.append(request)
            while True:
                await asyncio.sleep(0.01)
                yield StreamChunk(text="")

    report = await _run(Trickling(_working()), timeout_seconds=0.05)

    assert report.check(CheckName.STREAMING).status is CheckStatus.INCONCLUSIVE
    assert report.usable is True


async def test_a_completion_that_never_returns_is_a_timeout_that_proves_nothing() -> None:
    class Hanging(ScriptedClient):
        async def complete(self, request: LLMRequest) -> LLMResponse:
            self.requests.append(request)
            await asyncio.sleep(30)
            raise AssertionError("unreachable")

    report = await _run(Hanging({}), timeout_seconds=0.05)

    assert report.check(CheckName.REACHABLE).status is CheckStatus.INCONCLUSIVE
    assert report.check(CheckName.REACHABLE).detail == PAUSE
    assert report.model_calls == 2


# ---------------------------------------------------------------- a failure that passes

TRANSIENT = [
    pytest.param(LLMTimeoutError("slow"), id="timeout"),
    pytest.param(LLMRateLimitError("slow down"), id="rate limit"),
    pytest.param(LLMProviderError("overloaded", status_code=529), id="overloaded"),
    pytest.param(LLMProviderError("exploded", status_code=503), id="server error"),
    pytest.param(LLMNetworkError("reset"), id="network"),
]


@pytest.mark.parametrize("failure", TRANSIENT)
async def test_a_failure_that_passes_is_tried_once_more_after_a_pause(failure: LLMError) -> None:
    client = ListingClient(_working(**{COMPLETION: [failure, "ready"]}))
    sleeps = Sleeps()

    report = await _run(client, sleep=sleeps)

    assert client.keys == [COMPLETION, COMPLETION, NATIVE, STREAMING]
    assert sleeps.seconds == [2.0]
    assert report.check(CheckName.COMPLETION).status is CheckStatus.WORKS
    assert report.usable is True


@pytest.mark.parametrize("failure", TRANSIENT)
async def test_when_the_second_try_fails_too_the_first_check_is_inconclusive(
    failure: LLMError,
) -> None:
    client = ListingClient({COMPLETION: failure}, models=(MODEL,))

    report = await _run(client)

    assert _statuses(report) == {
        "reachable": "inconclusive",
        "completion": "skipped",
        "structured_output": "skipped",
        "streaming": "skipped",
        "model_list": "skipped",
    }
    assert report.check(CheckName.REACHABLE).detail == PAUSE
    assert (report.usable, report.structured_output_mode, report.model_calls) == (False, None, 2)


@pytest.mark.parametrize(
    ("failure", "pause"),
    [
        (LLMRateLimitError("slow", retry_after=3.0), 3.0),
        (LLMRateLimitError("slow", retry_after=0.5), 0.5),
        (LLMRateLimitError("slow", retry_after=90.0), 5.0),
        (LLMRateLimitError("slow"), 2.0),
        (LLMTimeoutError("slow"), 2.0),
    ],
)
async def test_the_pause_is_two_seconds_or_what_the_endpoint_asked_for_up_to_five(
    failure: LLMError, pause: float
) -> None:
    sleeps = Sleeps()

    await _run(ScriptedClient(_working(**{COMPLETION: [failure, "ready"]})), sleep=sleeps)

    assert sleeps.seconds == [pause]


async def test_the_default_pause_really_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    waited: list[float] = []

    async def record(seconds: float) -> None:
        waited.append(seconds)

    monkeypatch.setattr(asyncio, "sleep", record)
    client = ScriptedClient(_working(**{COMPLETION: [LLMTimeoutError("slow"), "ready"]}))

    await probe.test_connection(client, model=MODEL)

    assert waited == [2.0]


@pytest.mark.parametrize(
    "failure",
    [
        LLMAuthenticationError("bad key", status_code=401),
        LLMNetworkError("no such host", reason="dns"),
        LLMNetworkError("refused", reason="connect"),
        LLMNetworkError("bad cert", reason="tls"),
        LLMProviderError("a web page", status_code=200),
        LLMProviderError("bad request", status_code=400),
    ],
)
async def test_a_failure_that_does_not_pass_is_not_tried_again(failure: LLMError) -> None:
    client = ScriptedClient({COMPLETION: failure})
    sleeps = Sleeps()

    await _run(client, sleep=sleeps)

    assert client.keys == [COMPLETION]
    assert sleeps.seconds == []


async def test_a_failure_that_passes_and_then_one_that_does_not_is_reported_as_the_second() -> None:
    client = ScriptedClient(
        {COMPLETION: [LLMTimeoutError("slow"), LLMAuthenticationError("bad", status_code=401)]}
    )

    report = await _run(client)

    assert report.check(CheckName.REACHABLE).status is CheckStatus.FAILED
    assert "rejected the API key" in report.check(CheckName.REACHABLE).detail


async def test_a_structured_probe_that_gets_no_answer_twice_downgrades_nothing() -> None:
    client = ScriptedClient(_working(**{NATIVE: LLMTimeoutError("slow")}))

    report = await _run(client)

    assert report.check(CheckName.STRUCTURED_OUTPUT).status is CheckStatus.INCONCLUSIVE
    assert report.check(CheckName.STRUCTURED_OUTPUT).detail == PAUSE
    assert report.structured_output_mode is None
    assert report.usable is False
    assert [(a.mode, a.outcome) for a in report.structured_output_attempts] == [
        (StructuredOutputMode.NATIVE_SCHEMA, StructuredAttemptOutcome.INCONCLUSIVE)
    ]
    assert client.keys == [COMPLETION, NATIVE, NATIVE, STREAMING]
    assert report.check(CheckName.STREAMING).status is CheckStatus.WORKS


async def test_a_structured_probe_that_gets_no_answer_once_is_tried_again_and_counts() -> None:
    client = ScriptedClient(_working(**{NATIVE: [LLMRateLimitError("slow down"), VALID]}))

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA
    assert [a.outcome for a in report.structured_output_attempts] == [
        StructuredAttemptOutcome.WORKS
    ]


async def test_a_mode_refused_on_its_second_try_still_counts_against_it() -> None:
    client = ScriptedClient(
        _working(**{NATIVE: [LLMTimeoutError("slow"), LLMSchemaRejected("no schemas")]})
    )

    report = await _run(client)

    assert report.structured_output_mode is StructuredOutputMode.JSON_MODE
    assert [a.outcome for a in report.structured_output_attempts] == [
        StructuredAttemptOutcome.SCHEMA_REJECTED,
        StructuredAttemptOutcome.WORKS,
    ]


async def test_a_stream_that_gets_no_answer_twice_is_inconclusive_not_unavailable() -> None:
    client = ScriptedClient(_working(**{STREAMING: LLMTimeoutError("slow")}))

    report = await _run(client)

    streaming = report.check(CheckName.STREAMING)
    assert (streaming.status, streaming.detail) == (CheckStatus.INCONCLUSIVE, PAUSE)
    assert report.streaming is False
    assert report.usable is True
    assert client.keys == [COMPLETION, NATIVE, STREAMING, STREAMING]


async def test_a_stream_cut_off_once_and_then_whole_works() -> None:
    client = ScriptedClient(
        _working(**{STREAMING: [LLMNetworkError("stream ended before it was complete"), "go on"]})
    )

    report = await _run(client)

    assert report.check(CheckName.STREAMING).status is CheckStatus.WORKS


async def test_a_model_list_that_gets_no_answer_twice_is_inconclusive() -> None:
    client = ListingClient(_working(), models=LLMTimeoutError("slow"))

    report = await _run(client)

    listing = report.check(CheckName.MODEL_LIST)
    assert (listing.status, listing.detail) == (CheckStatus.INCONCLUSIVE, PAUSE)
    assert client.list_calls == 2
    assert report.model_ids == ()


async def test_a_model_list_that_gets_no_answer_once_is_read_the_second_time() -> None:
    client = ListingClient(_working(), models=[LLMRateLimitError("slow"), (MODEL,)])

    report = await _run(client)

    assert report.check(CheckName.MODEL_LIST).status is CheckStatus.WORKS
    assert report.model_ids == (MODEL,)
    assert report.model_calls == 3


async def test_a_real_client_whose_stream_is_cut_off_leaves_streaming_inconclusive() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if body.get("stream"):
            return httpx.Response(200, text='data: {"choices": [{"delta": {"content": "rea"}}]}\n')
        if "response_format" in body:
            return httpx.Response(200, json={"choices": [{"message": {"content": VALID}}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ready"}}]})

    client = build_client(
        "openai_compatible",
        base_url="https://api.example.com/v1",
        api_key=KEY,
        model=MODEL,
        transport=httpx.MockTransport(answer),
    )

    report = await probe.test_connection(client, model=MODEL, sleep=Sleeps())

    assert report.check(CheckName.STREAMING).status is CheckStatus.INCONCLUSIVE
    assert report.streaming is False


# ---------------------------------------------------------------- model list


@pytest.mark.parametrize(
    ("models", "says"),
    [
        (ModelListUnavailable("no listing"), "Not available. Optional"),
        (LLMProviderError(f"refused {KEY}", status_code=400), "could not be read"),
        ((), "empty model list"),
    ],
)
async def test_a_missing_model_list_is_an_ordinary_result(
    models: Sequence[str] | Exception, says: str
) -> None:
    report = await _run(ListingClient(_working(), models=models))

    listing = report.check(CheckName.MODEL_LIST)
    assert listing.status is CheckStatus.NOT_AVAILABLE
    assert says in listing.detail
    assert "by hand" in listing.detail
    assert report.model_ids == ()
    assert report.usable is True


async def test_a_client_that_cannot_list_models_is_not_asked() -> None:
    report = await _run(ScriptedClient(_working()))

    assert report.check(CheckName.MODEL_LIST).status is CheckStatus.NOT_AVAILABLE
    assert report.check(CheckName.MODEL_LIST).duration_ms is None


async def test_one_listed_model_is_counted_in_the_singular() -> None:
    report = await _run(ListingClient(_working(), models=(MODEL,)))

    assert "Available: 1 model." in report.check(CheckName.MODEL_LIST).detail


# ---------------------------------------------------------------- notes, and a real client


async def test_what_the_client_had_to_adapt_is_passed_on() -> None:
    notes = ("This endpoint does not accept stream_options.",)

    assert (await _run(ScriptedClient(_working(), notes=notes))).notes == notes
    assert (await _run(ScriptedClient(_working()))).notes == ()


def _gateway(request: httpx.Request) -> httpx.Response:
    """A Chat Completions gateway that ignores schemas, cannot stream, and echoes keys."""
    if request.method == "GET":
        return httpx.Response(404, json={"error": {"message": "no such route"}})
    body = json.loads(request.content)
    if body.get("stream"):
        return httpx.Response(400, json={"error": {"message": f"stream is not supported ({KEY})"}})
    if "max_completion_tokens" in body:
        return httpx.Response(
            400, json={"error": {"message": "unknown field max_completion_tokens"}}
        )
    prompt = body["messages"][-1]["content"]
    text = VALID if "JSON schema:" in prompt else ("ready" if "ready" in prompt else PROSE)
    return httpx.Response(
        200, json={"choices": [{"message": {"content": text}, "finish_reason": "stop"}]}
    )


async def test_a_real_client_against_a_gateway_that_ignores_schemas() -> None:
    client = build_client(
        "openai_compatible",
        base_url="https://api.example.com/v1",
        api_key=KEY,
        model=MODEL,
        transport=httpx.MockTransport(_gateway),
    )

    report = await probe.test_connection(client, model=MODEL)

    assert _statuses(report) == {
        "reachable": "works",
        "completion": "works",
        "structured_output": "works",
        "streaming": "not_available",
        "model_list": "not_available",
    }
    assert report.structured_output_mode is StructuredOutputMode.PROMPTED
    assert report.usable is True
    assert report.model_calls == 4
    assert len(report.notes) == 1
    assert "max_tokens" in report.notes[0]
    assert KEY not in report.model_dump_json()


@pytest.mark.parametrize(
    ("status", "body", "row", "says"),
    [
        (
            401,
            {"error": {"message": f"bad key {KEY}"}},
            CheckName.REACHABLE,
            "rejected the API key",
        ),
        (
            404,
            {"error": {"message": "Invalid URL"}},
            CheckName.REACHABLE,
            "base URL is probably wrong",
        ),
        (
            404,
            {"error": {"message": "The model does not exist", "code": "model_not_found"}},
            CheckName.COMPLETION,
            "does not know the model",
        ),
    ],
)
async def test_a_real_client_turns_statuses_into_the_right_row(
    status: int, body: dict[str, Any], row: CheckName, says: str
) -> None:
    client = build_client(
        "openai_compatible",
        base_url="https://api.example.com",
        api_key=KEY,
        model=MODEL,
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body)),
    )

    report = await probe.test_connection(client, model=MODEL)

    assert report.check(row).status is CheckStatus.FAILED
    assert says in report.check(row).detail
    assert report.usable is False
    assert KEY not in report.model_dump_json()


async def test_a_model_list_that_never_returns_is_inconclusive() -> None:
    class Hanging(ListingClient):
        async def list_models(self) -> tuple[str, ...]:
            self.list_calls += 1
            await asyncio.sleep(30)
            raise AssertionError("unreachable")

    client = Hanging(_working())

    report = await _run(client, timeout_seconds=0.05)

    assert report.check(CheckName.MODEL_LIST).status is CheckStatus.INCONCLUSIVE
    assert client.list_calls == 2
