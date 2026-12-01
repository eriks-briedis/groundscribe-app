"""Testing a model connection: the operations the application needs, one by one.

"The endpoint answered" is not the question a person setting up a connection is
asking. The question is whether drafting, requested edits and claim checking
will work through it, and that depends on things that differ between endpoints
calling themselves compatible: whether this model answers a plain chat request,
whether a JSON schema is honoured or merely accepted, whether replies can be
streamed. So the test makes a few small, explicit requests and reports each
capability on a line of its own.

**It is small and bounded.** At most :data:`MAX_MODEL_CALLS` model calls: one
plain completion, at most one per structured-output mode, one streamed
completion, and a second try of each that failed in a way that passes; a working
endpoint takes three. Listing the models is one further request (two at most)
that calls no model. Each is limited to ``timeout_seconds``, and a check whose
precondition failed is reported as skipped rather than attempted.

**A failure that passes is not a finding.** A rate limit, an overloaded or
failing server, a timeout and a connection that broke off say nothing about
what the endpoint supports. Each such failure is tried once more after a short
pause; if the second try fails the same way the check is ``inconclusive``, and
nothing is concluded from it: a structured-output mode is not given up on, and
a stream is not called unavailable. Failures that are the endpoint's answer
(a rejected key, a schema it refuses, a wrong path, a host that does not exist)
are reported at once.

**Structured output is verified, not assumed.** Some gateways accept a JSON
schema and silently ignore it. The schema probe therefore asks a question in
plain words, *without* asking for JSON: an endpoint that enforces the schema
answers with a matching object anyway, and one that ignores it answers in prose
and is caught. The weaker modes are then tried in turn, the prompted one through
the very template a real generation uses.

**It stores nothing but its model calls.** No database, no file: the report is the return
value, and what to do with it is the caller's decision. The calls themselves are recorded,
like those of any other feature, when the caller hands in a :class:`ProbeTrace`; a record is
written for each, in a short transaction of its own, so the endpoint's slowness is never
waited on with one open. A record that cannot be written is logged, by kind of failure only,
and the test goes on: the report is the same, and no timing in it includes the time the
writing took.

**Every sentence in the report is written here.** A detail never quotes what the
endpoint sent back, so a key the endpoint echoed cannot reach it.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final, TypeVar

from pydantic import BaseModel, ConfigDict

from groundscribe.llm.capabilities import (
    ALL_STRUCTURED_OUTPUT_MODES,
    DeclaresStructuredOutputModes,
    ModelLister,
    ReportsCompatibility,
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
from groundscribe.llm.generation import (
    append_schema_instructions,
    classify_transport,
    render_schema_instructions,
    strip_code_fence,
)
from groundscribe.llm.protocol import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    RetryPolicy,
    RuntimeConfig,
)
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.paths import prompts_root
from groundscribe.prompts import PromptStore
from groundscribe.provenance import models
from groundscribe.provenance.enums import InvocationOutcome, RetryType
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.schemas import EffectiveRequest, Message, TokenUsage

_log = event_logger(__name__)

#: The most model calls one test can make: a plain completion, one attempt per
#: structured-output mode, and a streamed completion, each tried a second time.
MAX_MODEL_CALLS: Final = 2 * (2 + len(ALL_STRUCTURED_OUTPUT_MODES))

#: How long to wait before the second try of a check that failed in a way that
#: passes, unless the endpoint named a wait of its own.
RETRY_PAUSE_SECONDS: Final = 2.0

#: The longest wait an endpoint can ask for: the person is watching the test.
MAX_RETRY_PAUSE_SECONDS: Final = 5.0

#: How long each request of the test may take.
#:
#: Short beside a generation's limit, and still long enough for a local server
#: to load a model it has not yet got in memory, which is the slowest honest
#: thing a first request can meet.
DEFAULT_TIMEOUT_SECONDS: Final = 60.0

#: The output budget of every probe.
#:
#: The answers are a few tokens long, so on an ordinary model this ceiling is
#: never approached and costs nothing. It is set this high for reasoning models,
#: which spend from the same budget *before* they write anything visible: with a
#: budget of a few dozen tokens such a model returns an empty reply, and a
#: working connection would be reported as broken.
PROBE_MAX_OUTPUT_TOKENS: Final = 1024

#: The version every probe is recorded under: a probe is written in this module, not rendered
#: from a template, and its words change only with the code.
PROBE_VERSION: Final = "1"

_PLAIN_PROMPT: Final = "This is a connection test. Reply with the single word: ready"

#: Asked under a schema. It deliberately does not mention JSON — see the module
#: docstring.
_QUESTION: Final = (
    "This is a connection test. Is seven greater than three? "
    "Also say how confident you are: high or low."
)

#: Added under JSON mode, where nothing tells the model the fields but the
#: prompt, exactly as in a real generation under that mode.
_JSON_WORDS: Final = (
    'Reply with a JSON object with exactly two fields: "answer", a boolean, and '
    '"confidence", either "high" or "low". Return only the JSON object.'
)


class _Confidence(StrEnum):
    HIGH = "high"
    LOW = "low"


class ConnectionProbe(BaseModel):
    """The tiny answer the structured-output probes ask for.

    Two fields of the two kinds that go wrong first: a boolean, which a model
    answering in prose writes as "yes", and a closed set of strings.
    """

    model_config = ConfigDict(extra="forbid")

    answer: bool
    confidence: _Confidence


class CheckName(StrEnum):
    """The rows of a report, in the order they are shown."""

    REACHABLE = "reachable"
    COMPLETION = "completion"
    STRUCTURED_OUTPUT = "structured_output"
    STREAMING = "streaming"
    MODEL_LIST = "model_list"


class CheckStatus(StrEnum):
    """How one check ended.

    ``NOT_AVAILABLE`` is an ordinary answer for an optional capability, not a
    fault. ``SKIPPED`` means the check was not attempted because an earlier one
    it depends on did not pass. ``INCONCLUSIVE`` means the endpoint did not
    answer, twice: nothing is known about the capability, and testing again may
    find out.
    """

    WORKS = "works"
    NOT_AVAILABLE = "not_available"
    FAILED = "failed"
    SKIPPED = "skipped"
    INCONCLUSIVE = "inconclusive"


class StructuredAttemptOutcome(StrEnum):
    """What one structured-output mode did when it was tried."""

    WORKS = "works"
    #: The endpoint refused the request because of the schema.
    SCHEMA_REJECTED = "schema_rejected"
    #: The endpoint took the request and the reply did not fit the schema.
    NOT_HONOURED = "not_honoured"
    #: The request failed for some other reason.
    ERROR = "error"
    #: The endpoint did not answer, twice, so nothing is known about the mode.
    INCONCLUSIVE = "inconclusive"


class StructuredAttempt(BaseModel):
    """One mode tried, and how it went."""

    model_config = ConfigDict(frozen=True)

    mode: StructuredOutputMode
    outcome: StructuredAttemptOutcome


class CheckResult(BaseModel):
    """One row of the report.

    ``detail`` is one or two plain sentences for the person setting the
    connection up; ``needed_for`` says what depends on the capability.
    """

    model_config = ConfigDict(frozen=True)

    name: CheckName
    status: CheckStatus
    detail: str
    needed_for: str
    duration_ms: int | None = None


class ConnectionReport(BaseModel):
    """Everything one connection test found."""

    model_config = ConfigDict(frozen=True)

    model: str
    #: Always all five checks, in :class:`CheckName` order.
    checks: tuple[CheckResult, ...]
    #: Reachable, completes, and has some structured-output mode that works. Not
    #: so when a check is ``inconclusive``: the row says which.
    usable: bool
    #: The strongest mode that produced a valid reply, or ``None``.
    structured_output_mode: StructuredOutputMode | None
    #: Every mode tried, in the order tried, including the ones that failed.
    structured_output_attempts: tuple[StructuredAttempt, ...] = ()
    streaming: bool
    #: What the endpoint listed, when it lists anything.
    model_ids: tuple[str, ...] = ()
    #: How the client had to adapt to this endpoint, one sentence each.
    notes: tuple[str, ...] = ()
    #: How many model calls the test made, second tries included; never more
    #: than ``MAX_MODEL_CALLS``.
    model_calls: int
    total_ms: int

    def check(self, name: CheckName) -> CheckResult:
        """The row for one check."""
        return next(result for result in self.checks if result.name is name)


@dataclass(frozen=True)
class ProbeTrace:
    """Where the calls of a test are recorded: the operation they belong to, and the endpoint.

    ``api_type`` is the wire dialect the connection speaks, as a call of a saved
    connection records it. There is no connection id: what is tested may not be saved.
    """

    recorder: ProvenanceRecorder
    operation: models.Operation
    api_type: str


_NEEDED_FOR: Final = {
    CheckName.REACHABLE: "Everything that uses a model.",
    CheckName.COMPLETION: "Drafts and revisions of the whole article.",
    CheckName.STRUCTURED_OUTPUT: "Claim checking, requested edits and editorial review.",
    CheckName.STREAMING: "Optional. Without it, drafts and revisions arrive in one piece.",
    CheckName.MODEL_LIST: "Optional. Without it, the model identifier is typed by hand.",
}

_BASE_URL_HINTS: Final = {
    "openai": (
        "For an OpenAI-compatible endpoint it must include the version segment, "
        "for example https://api.example.com/v1."
    ),
    "anthropic": (
        "For the Anthropic Messages API enter the endpoint's root, "
        "for example https://api.example.com, without /v1/messages."
    ),
    "ollama": "For Ollama enter the server's root, for example http://localhost:11434.",
}

_NO_ANSWER: Final = "The endpoint did not answer in time. Run the test again."

_ONE_PIECE: Final = "Drafts and edits will arrive in one piece. Nothing else is affected."
_BY_HAND: Final = "Optional: keep typing the model identifier by hand."


async def test_connection(
    client: LLMClient,
    *,
    model: str,
    prompts: PromptStore | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] | None = None,
    trace: ProbeTrace | None = None,
) -> ConnectionReport:
    """Probe ``client`` with ``model`` and report what works.

    Never raises for anything the endpoint does: every failure becomes a row.
    ``prompts`` is where the prompted-mode instructions are rendered from and
    defaults to the shipped templates; ``clock`` and ``sleep`` exist so tests
    get stable timings and do not wait. With a ``trace``, each model call made
    is recorded under its operation.
    """
    probe = _Probe(
        client=client,
        model=model,
        prompts=prompts or PromptStore(prompts_root()),
        timeout=timeout_seconds,
        clock=clock,
        sleep=sleep or asyncio.sleep,
        trace=trace,
    )
    return await probe.run()


# Pytest collects any ``test_*`` function it finds in a test module's namespace,
# and a test importing this one by name would otherwise have it run as a test.
test_connection.__test__ = False  # type: ignore[attr-defined]


class _Probe:
    """One run of the test: the client, the limits, and what was found so far."""

    def __init__(
        self,
        *,
        client: LLMClient,
        model: str,
        prompts: PromptStore,
        timeout: float,
        clock: Callable[[], float],
        sleep: Callable[[float], Awaitable[None]],
        trace: ProbeTrace | None,
    ) -> None:
        self._client = client
        self._model = model
        self._prompts = prompts
        self._timeout = timeout
        self._clock = clock
        #: Time spent writing records so far: left out of every timing the report gives.
        self._recording = 0.0
        self._sleep = sleep
        self._trace = trace
        self._calls = 0
        self._results: dict[CheckName, CheckResult] = {}
        #: The call recorded last, and what a second try is the retry of, with why.
        self._latest: models.ModelInvocation | None = None
        self._retrying: tuple[models.ModelInvocation, RetryType] | None = None

    async def run(self) -> ConnectionReport:
        started = self._now()
        attempts: tuple[StructuredAttempt, ...] = ()
        mode: StructuredOutputMode | None = None
        model_ids: tuple[str, ...] = ()

        await self._check_completion()
        if self._works(CheckName.COMPLETION):
            mode, attempts = await self._check_structured_output()
            await self._check_streaming()
        else:
            reason = (
                "the plain completion did not work"
                if self._works(CheckName.REACHABLE)
                else "the endpoint could not be used"
            )
            if self._inconclusive(CheckName.REACHABLE):
                reason = "the endpoint did not answer"
            self._skip(CheckName.COMPLETION, "the endpoint could not be used")
            self._skip(CheckName.STRUCTURED_OUTPUT, reason)
            self._skip(CheckName.STREAMING, reason)
        if self._works(CheckName.REACHABLE):
            model_ids = await self._check_model_list()
        else:
            self._skip(CheckName.MODEL_LIST, "the endpoint could not be used")

        return ConnectionReport(
            model=self._model,
            checks=tuple(self._results[name] for name in CheckName),
            usable=mode is not None,
            structured_output_mode=mode,
            structured_output_attempts=attempts,
            streaming=self._works(CheckName.STREAMING),
            model_ids=model_ids,
            notes=(
                self._client.compatibility_notes
                if isinstance(self._client, ReportsCompatibility)
                else ()
            ),
            model_calls=self._calls,
            total_ms=self._elapsed_ms(started),
        )

    # ------------------------------------------------------------------
    # Reachable, and a plain completion
    # ------------------------------------------------------------------

    async def _check_completion(self) -> None:
        """One plain request, which answers the first two rows at once.

        Whatever comes back says whether the endpoint was reached and the key
        accepted; an answer with text in it says the model completes.
        """
        started = self._now()
        try:
            response = await self._twice(
                lambda: self._complete(StructuredOutputMode.NONE, _PLAIN_PROMPT, "completion")
            )
        except _NoAnswer:
            self._set(
                CheckName.REACHABLE, CheckStatus.INCONCLUSIVE, _NO_ANSWER, self._elapsed_ms(started)
            )
            return
        except LLMError as exc:
            elapsed = self._elapsed_ms(started)
            reached, detail = self._first_failure(exc)
            if reached:
                self._set(CheckName.REACHABLE, CheckStatus.WORKS, _REACHED, elapsed)
                self._set(CheckName.COMPLETION, CheckStatus.FAILED, detail, elapsed)
            else:
                self._set(CheckName.REACHABLE, CheckStatus.FAILED, detail, elapsed)
            return

        elapsed = self._elapsed_ms(started)
        self._set(CheckName.REACHABLE, CheckStatus.WORKS, _REACHED, elapsed)
        if response.refusal is not None:
            status, detail = CheckStatus.FAILED, "The model declined to answer the test question."
        elif response.raw_text.strip():
            status, detail = CheckStatus.WORKS, "Works. The model answered a plain request."
        elif response.truncated:
            status, detail = (
                CheckStatus.FAILED,
                f"The model used the whole test budget of {PROBE_MAX_OUTPUT_TOKENS} tokens "
                "without writing any visible text. It is probably spending the budget on "
                "reasoning; choose a model or a reasoning setting that leaves room for an answer.",
            )
        else:
            status, detail = CheckStatus.FAILED, "The model returned an empty reply."
        self._set(CheckName.COMPLETION, status, detail, elapsed)

    def _first_failure(self, exc: LLMError) -> tuple[bool, str]:
        """Whether the endpoint was reached with an accepted key, and what to say.

        ``True`` means the failure is about this model or this request, so it
        belongs on the completion row; ``False`` means nothing can be said about
        the model at all, and it belongs on the first row.
        """
        if isinstance(exc, LLMNetworkError):
            return False, _NETWORK_DETAILS[exc.reason]
        if isinstance(exc, LLMAuthenticationError):
            if exc.status_code == 403:
                return False, (
                    "The endpoint refused this key (HTTP 403). The key is not allowed to use "
                    "this endpoint or this model; check its permissions."
                )
            return False, (
                "The endpoint rejected the API key. Check the key, "
                "or enter one if the field is empty."
            )
        if isinstance(exc, LLMModelNotFoundError):
            return True, (
                f"The endpoint does not know the model “{self._model}”. Check the model "
                "identifier; it has to be spelled exactly as the endpoint names it."
            )
        if isinstance(exc, LLMNotFoundError):
            return False, (
                "The endpoint answered “not found” (HTTP 404), so the base URL is probably "
                f"wrong. {self._base_url_hint()}"
            )
        if isinstance(exc, LLMProviderError) and exc.status_code is not None:
            return self._status_failure(exc.status_code)
        return False, (
            "The endpoint answered, but not in the form this API type expects. "
            "Check the base URL and the API type."
        )

    def _status_failure(self, status: int) -> tuple[bool, str]:
        if 300 <= status < 400:
            return False, (
                "The endpoint answered with a redirect, which GroundScribe does not follow. "
                "Enter the address it redirects to as the base URL."
            )
        if status < 300:
            return False, (
                "The address answered, but not as a model API; it probably serves a web "
                f"page. {self._base_url_hint()}"
            )
        return True, (
            f"The endpoint rejected a minimal chat request (HTTP {status}). It may not "
            "speak this API type, or this model may not accept chat requests."
        )

    def _base_url_hint(self) -> str:
        return _BASE_URL_HINTS.get(
            self._client.metadata.provider, "Check the path at the end of the base URL."
        )

    # ------------------------------------------------------------------
    # Structured output
    # ------------------------------------------------------------------

    async def _check_structured_output(
        self,
    ) -> tuple[StructuredOutputMode | None, tuple[StructuredAttempt, ...]]:
        """Try each mode, strongest first, and stop at the first valid reply.

        JSON mode is passed over when a schema was accepted and then ignored.
        Both travel in the same request field, so an endpoint that silently
        drops one gives no reason to think it applies the other — and JSON mode
        cannot be verified from outside, because a model told in words to
        answer in JSON does so whether or not the endpoint enforces anything.
        The prompted mode depends on nothing the endpoint might ignore.
        """
        started = self._now()
        attempts: list[StructuredAttempt] = []
        ignored = False
        for mode in self._modes():
            if ignored and mode is StructuredOutputMode.JSON_MODE:
                continue
            outcome = await self._try_mode(mode)
            attempts.append(StructuredAttempt(mode=mode, outcome=outcome))
            if outcome is StructuredAttemptOutcome.INCONCLUSIVE:
                # No answer says nothing about this mode, and the weaker ones
                # would only be chosen because this one could not be asked.
                self._set(
                    CheckName.STRUCTURED_OUTPUT,
                    CheckStatus.INCONCLUSIVE,
                    _NO_ANSWER,
                    self._elapsed_ms(started),
                )
                return None, tuple(attempts)
            ignored = ignored or (
                mode is StructuredOutputMode.NATIVE_SCHEMA
                and outcome is StructuredAttemptOutcome.NOT_HONOURED
            )
            if outcome is StructuredAttemptOutcome.WORKS:
                self._set(
                    CheckName.STRUCTURED_OUTPUT,
                    CheckStatus.WORKS,
                    _structured_detail(mode, attempts[:-1]),
                    self._elapsed_ms(started),
                )
                return mode, tuple(attempts)
        self._set(
            CheckName.STRUCTURED_OUTPUT,
            CheckStatus.FAILED,
            "No structured-output mode produced a valid reply: the model did not return the "
            "requested JSON even with the schema written into the prompt. Claim checking "
            "needs this; try a more capable model.",
            self._elapsed_ms(started),
        )
        return None, tuple(attempts)

    def _modes(self) -> tuple[StructuredOutputMode, ...]:
        """The modes worth trying, which is the client's to say."""
        if isinstance(self._client, DeclaresStructuredOutputModes):
            declared = self._client.structured_output_modes
            return tuple(mode for mode in ALL_STRUCTURED_OUTPUT_MODES if mode in declared)
        return ALL_STRUCTURED_OUTPUT_MODES

    async def _try_mode(self, mode: StructuredOutputMode) -> StructuredAttemptOutcome:
        try:
            response = await self._twice(
                lambda: self._complete(
                    mode,
                    self._structured_prompt(mode),
                    f"structured.{mode.value}",
                    output_schema=ConnectionProbe.model_json_schema(),
                )
            )
        except _NoAnswer:
            return StructuredAttemptOutcome.INCONCLUSIVE
        except LLMSchemaRejected:
            return StructuredAttemptOutcome.SCHEMA_REJECTED
        except LLMError:
            return StructuredAttemptOutcome.ERROR
        if response.refusal is None and _fits(response.raw_text):
            return StructuredAttemptOutcome.WORKS
        return StructuredAttemptOutcome.NOT_HONOURED

    def _structured_prompt(self, mode: StructuredOutputMode) -> str:
        """What the model is asked under ``mode`` — as a real generation would ask."""
        if mode is StructuredOutputMode.JSON_MODE:
            return f"{_QUESTION}\n\n{_JSON_WORDS}"
        if mode is StructuredOutputMode.PROMPTED:
            instructions = render_schema_instructions(
                self._prompts,
                schema_name=ConnectionProbe.__name__,
                output_schema=ConnectionProbe.model_json_schema(),
            )
            return append_schema_instructions(_QUESTION, instructions)
        return _QUESTION

    # ------------------------------------------------------------------
    # Streaming
    # ------------------------------------------------------------------

    async def _check_streaming(self) -> None:
        started = self._now()
        request = self._request(StructuredOutputMode.NONE, _PLAIN_PROMPT, "streaming")
        try:
            text = await self._twice(lambda: self._streamed(request))
        except _NoAnswer:
            status, detail = CheckStatus.INCONCLUSIVE, _NO_ANSWER
        except LLMError:
            status, detail = (
                CheckStatus.NOT_AVAILABLE,
                f"Not available on this endpoint. {_ONE_PIECE}",
            )
        else:
            if text.strip():
                status, detail = (
                    CheckStatus.WORKS,
                    "Works. Drafts and edits appear as they are written.",
                )
            else:
                status, detail = (
                    CheckStatus.NOT_AVAILABLE,
                    f"Not available on this endpoint. {_ONE_PIECE}",
                )
        self._set(CheckName.STREAMING, status, detail, self._elapsed_ms(started))

    async def _streamed(self, request: LLMRequest) -> str:
        """The text of one counted streamed call, held to the test's own timeout."""
        self._calls += 1
        started_at = self._started()
        text = ""
        usage: TokenUsage | None = None
        try:
            async with asyncio.timeout(self._timeout):
                async for chunk in self._client.stream(request):
                    text += chunk.text
                    usage = chunk.usage or usage
        except TimeoutError:
            failure = LLMTimeoutError("the connection test timed out")
            await self._record_failure(request, started_at, failure)
            raise failure from None
        except LLMError as failure:
            await self._record_failure(request, started_at, failure)
            raise
        await self._record(request, started_at, InvocationOutcome.ACCEPTED, text, usage)
        return text

    # ------------------------------------------------------------------
    # Model list
    # ------------------------------------------------------------------

    async def _check_model_list(self) -> tuple[str, ...]:
        started = self._now()
        if not isinstance(self._client, ModelLister):
            self._set(CheckName.MODEL_LIST, CheckStatus.NOT_AVAILABLE, f"Not available. {_BY_HAND}")
            return ()
        try:
            model_ids = await self._twice(self._listed)
        except _NoAnswer:
            self._set(
                CheckName.MODEL_LIST,
                CheckStatus.INCONCLUSIVE,
                _NO_ANSWER,
                self._elapsed_ms(started),
            )
            return ()
        except ModelListUnavailable:
            model_ids, detail = (), f"Not available. {_BY_HAND}"
        except LLMError:
            model_ids, detail = (), f"The model list could not be read. {_BY_HAND}"
        else:
            detail = f"The endpoint returned an empty model list. {_BY_HAND}"
        elapsed = self._elapsed_ms(started)
        if not model_ids:
            self._set(CheckName.MODEL_LIST, CheckStatus.NOT_AVAILABLE, detail, elapsed)
            return ()
        count = f"{len(model_ids)} model{'s' if len(model_ids) != 1 else ''}"
        listed = (
            f"“{self._model}” is in the list."
            if self._model in model_ids
            else f"“{self._model}” is not in the list, which is fine if it is an alias."
        )
        self._set(CheckName.MODEL_LIST, CheckStatus.WORKS, f"Available: {count}. {listed}", elapsed)
        return model_ids

    async def _listed(self) -> tuple[str, ...]:
        """One read of the model list, held to the test's own timeout."""
        assert isinstance(self._client, ModelLister)
        try:
            async with asyncio.timeout(self._timeout):
                return await self._client.list_models()
        except TimeoutError:
            raise LLMTimeoutError("the connection test timed out") from None

    # ------------------------------------------------------------------
    # Plumbing
    # ------------------------------------------------------------------

    async def _twice(self, attempt: Callable[[], Awaitable[_T]]) -> _T:
        """``attempt``, and once more after a pause if it failed in a way that passes.

        Raises :class:`_NoAnswer` when the second try fails that way too. A
        failure that is an answer is raised as it is, from either try.
        """
        try:
            return await attempt()
        except LLMError as first:
            if not _passes(first):
                raise
            if self._latest is not None:
                self._retrying = (self._latest, classify_transport(first).retry_type)
            await self._sleep(_pause(first))
        try:
            return await attempt()
        except LLMError as second:
            if _passes(second):
                raise _NoAnswer from None
            raise
        finally:
            self._retrying = None

    def _request(
        self,
        mode: StructuredOutputMode,
        prompt: str,
        label: str,
        *,
        output_schema: dict[str, object] | None = None,
    ) -> LLMRequest:
        return LLMRequest(
            call_key=f"connection_test.{label}",
            prompt=prompt,
            schema_name=ConnectionProbe.__name__ if output_schema else None,
            output_schema=output_schema,
            runtime=RuntimeConfig(
                provider=self._client.metadata.provider,
                model=self._model,
                max_output_tokens=PROBE_MAX_OUTPUT_TOKENS,
                structured_output_mode=mode,
                timeout_seconds=self._timeout,
                # One attempt: a test that retried would hide exactly the
                # flakiness it is there to show, and would not be bounded.
                retry_policy=RetryPolicy(max_attempts=1),
            ),
        )

    async def _complete(
        self,
        mode: StructuredOutputMode,
        prompt: str,
        label: str,
        *,
        output_schema: dict[str, object] | None = None,
    ) -> LLMResponse:
        """One counted model call, held to the test's own timeout.

        The client has its timeout too; this one is here so the bound holds for
        any client, including one that trickles bytes forever.
        """
        self._calls += 1
        request = self._request(mode, prompt, label, output_schema=output_schema)
        started_at = self._started()
        try:
            async with asyncio.timeout(self._timeout):
                response = await self._client.complete(request)
        except TimeoutError:
            failure = LLMTimeoutError("the connection test timed out")
            await self._record_failure(request, started_at, failure)
            raise failure from None
        except LLMError as failure:
            await self._record_failure(request, started_at, failure)
            raise
        await self._record(
            request,
            started_at,
            _outcome_of(response),
            response.raw_text,
            response.usage,
            response.refusal,
        )
        return response

    def _started(self) -> datetime | None:
        """When a call is sent, by the recorder's clock; ``None`` where nothing is recorded."""
        return self._trace.recorder.clock() if self._trace is not None else None

    async def _record_failure(
        self, request: LLMRequest, started_at: datetime | None, failure: LLMError
    ) -> None:
        await self._record(
            request,
            started_at,
            classify_transport(failure).outcome,
            "",
            None,
            str(failure),
        )

    async def _record(
        self,
        request: LLMRequest,
        started_at: datetime | None,
        outcome: InvocationOutcome,
        raw: str,
        usage: TokenUsage | None,
        error: str | None = None,
    ) -> None:
        """Write one call under the test's operation, if the caller asked for that.

        In a thread: the write waits for the database, and the loop must not.
        """
        trace = self._trace
        if trace is None:
            return
        parent, retry_type = self._retrying or (None, None)
        began = self._clock()
        try:
            self._latest = await asyncio.to_thread(
                trace.recorder.record_model_invocation,
                trace.operation,
                request=_effective(request),
                api_type=trace.api_type,
                model=self._model,
                outcome=outcome,
                raw_response=raw or None,
                parent=parent,
                retry_type=retry_type,
                usage=usage,
                error_message=error,
                started_at=started_at,
            )
        except Exception as failure:
            # A record that could not be written is a gap in the trace, never a reason to
            # lose what the test found. Only the kind of failure is logged: what the
            # call sent and was answered is not for a log line.
            _log.error(
                "connection_test.recording_failed",
                Correlation(operation_id=trace.operation.id),
                error_type=type(failure).__name__,
            )
        finally:
            self._recording += self._clock() - began

    def _set(
        self, name: CheckName, status: CheckStatus, detail: str, duration_ms: int | None = None
    ) -> None:
        self._results[name] = CheckResult(
            name=name,
            status=status,
            detail=detail,
            needed_for=_NEEDED_FOR[name],
            duration_ms=duration_ms,
        )

    def _skip(self, name: CheckName, reason: str) -> None:
        """Mark a check as not attempted, unless it already has a result."""
        if name not in self._results:
            self._set(name, CheckStatus.SKIPPED, f"Not tested, because {reason}.")

    def _inconclusive(self, name: CheckName) -> bool:
        result = self._results.get(name)
        return result is not None and result.status is CheckStatus.INCONCLUSIVE

    def _works(self, name: CheckName) -> bool:
        result = self._results.get(name)
        return result is not None and result.status is CheckStatus.WORKS

    def _now(self) -> float:
        """The clock's reading less the time spent recording, so no timing includes a record."""
        return self._clock() - self._recording

    def _elapsed_ms(self, started: float) -> int:
        return max(0, round((self._now() - started) * 1000))


_T = TypeVar("_T")


class _NoAnswer(Exception):
    """A check's second try failed in a way that passes, as its first did."""


def _passes(exc: LLMError) -> bool:
    """Whether a failure says something about the moment, and nothing about the endpoint.

    A rate limit, a server that is overloaded or failing, a timeout, and a
    connection that broke off. Not a host that does not exist, a refused
    connection or a certificate: those are the address, and the same address
    gives the same answer a moment later.
    """
    if isinstance(exc, LLMRateLimitError | LLMTimeoutError):
        return True
    if isinstance(exc, LLMNetworkError):
        return exc.reason == "other"
    return isinstance(exc, LLMProviderError) and (exc.status_code or 0) >= 500


def _pause(exc: LLMError) -> float:
    """How long to wait before the second try: the endpoint's own figure, up to a limit."""
    if isinstance(exc, LLMRateLimitError) and exc.retry_after is not None:
        return min(exc.retry_after, MAX_RETRY_PAUSE_SECONDS)
    return RETRY_PAUSE_SECONDS


_REACHED: Final = "Works. The endpoint answered and accepted the request."

_NETWORK_DETAILS: Final = {
    "dns": ("The host name in the base URL could not be found. Check it for typing mistakes."),
    "tls": (
        "A secure connection could not be set up: the endpoint's certificate was not "
        "accepted. Check that the base URL uses the right one of http and https, and "
        "that the certificate is valid."
    ),
    "connect": (
        "Nothing accepted the connection at this address. Check the host and the port, "
        "and that the server is running."
    ),
    "other": (
        "The endpoint could not be reached. Check the base URL, and that the server is running."
    ),
}


def _effective(request: LLMRequest) -> EffectiveRequest:
    """A probe as it is recorded: the call's label as the template, and the words it was sent."""
    runtime = request.runtime
    return EffectiveRequest(
        template_id=request.call_key,
        template_version=PROBE_VERSION,
        rendered_prompt=request.prompt,
        messages=[Message(role="user", content=request.prompt)],
        output_schema=request.output_schema,
        provider_config=runtime.as_provider_config() if runtime is not None else {},
    )


def _outcome_of(response: LLMResponse) -> InvocationOutcome:
    """How a reply that arrived ended, as far as the endpoint is concerned."""
    if response.refusal is not None:
        return InvocationOutcome.REFUSED
    if response.truncated:
        return InvocationOutcome.TRUNCATED
    return InvocationOutcome.ACCEPTED


def _fits(raw: str) -> bool:
    """Whether a reply is a JSON object that validates as the probe's schema.

    Read the way the generator reads a reply — a code fence around the object
    is not held against it — so the test passes exactly what a generation would.
    """
    try:
        ConnectionProbe.model_validate(json.loads(strip_code_fence(raw)))
    except (ValueError, RecursionError):
        return False
    return True


_MODE_WORKS: Final = {
    StructuredOutputMode.NATIVE_SCHEMA: "Works. The endpoint enforces a JSON schema.",
    StructuredOutputMode.JSON_MODE: (
        "Works in JSON mode: the endpoint is asked for JSON, and GroundScribe checks the fields."
    ),
    StructuredOutputMode.PROMPTED: (
        "Works in prompted mode: the schema is written into the prompt, "
        "and GroundScribe checks the reply."
    ),
}

_WHY_NOT: Final = {
    (StructuredOutputMode.NATIVE_SCHEMA, StructuredAttemptOutcome.SCHEMA_REJECTED): (
        "The endpoint rejected a JSON schema."
    ),
    (StructuredOutputMode.NATIVE_SCHEMA, StructuredAttemptOutcome.NOT_HONOURED): (
        "The endpoint accepted a JSON schema but did not apply it, "
        "so its JSON mode was not relied on either."
    ),
    (StructuredOutputMode.NATIVE_SCHEMA, StructuredAttemptOutcome.ERROR): (
        "A request with a JSON schema failed."
    ),
    (StructuredOutputMode.JSON_MODE, StructuredAttemptOutcome.SCHEMA_REJECTED): (
        "JSON mode was rejected."
    ),
    (StructuredOutputMode.JSON_MODE, StructuredAttemptOutcome.NOT_HONOURED): (
        "JSON mode did not return the requested fields."
    ),
    (StructuredOutputMode.JSON_MODE, StructuredAttemptOutcome.ERROR): "A JSON-mode request failed.",
}


def _structured_detail(mode: StructuredOutputMode, earlier: list[StructuredAttempt]) -> str:
    """The row's sentence: the mode that works, and why the stronger ones do not."""
    reasons = [_WHY_NOT[(attempt.mode, attempt.outcome)] for attempt in earlier]
    return " ".join([_MODE_WORKS[mode], *reasons])


__all__ = [
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_MODEL_CALLS",
    "MAX_RETRY_PAUSE_SECONDS",
    "PROBE_MAX_OUTPUT_TOKENS",
    "PROBE_VERSION",
    "RETRY_PAUSE_SECONDS",
    "CheckName",
    "CheckResult",
    "CheckStatus",
    "ConnectionProbe",
    "ConnectionReport",
    "ProbeTrace",
    "StructuredAttempt",
    "StructuredAttemptOutcome",
    "test_connection",
]
