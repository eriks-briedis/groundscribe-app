"""Generation and the structured-output repair ladder.

The one path to a model. It ties together the prompt store, the client protocol
and the provenance recorder so that a model call cannot go unrecorded or
unvalidated. Which model is not decided here: every call is handed a
:class:`~groundscribe.llm.target.ModelTarget`.

The ladder is the interesting part:

1. **feedback retry** — re-send the original request with the validation errors
   appended. The model keeps its full task context and is told only what was
   wrong.
2. **constrained repair** — replace the task framing with the dedicated repair
   prompt carrying the schema, the rejected output and the errors. By this point
   the original framing has failed twice, and repeating it is what keeps it
   failing the same way.
3. **escalate** — give up and say so.

Every rung is recorded as an ordered, typed child invocation, so the sequence is
legible afterwards; a bare retry count could not tell this apart from three
rate-limit retries, which needs a completely different fix.

Three boundaries are deliberate:

- **Nothing unvalidated is ever returned.** Invalid output, a refusal, or an
  exhausted ladder raises :class:`GenerationFailed` instead.
- **The generator does not own the operation.** It records invocations beneath
  the operation it is given; opening, finishing and failing that operation is
  the caller's business.
- **No database transaction is open while a model is being called.** The
  recorder writes each invocation in a transaction of its own, after the call
  returns.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum, auto
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMError,
    LLMNetworkError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import LLMRequest, LLMResponse, RetryPolicy, RuntimeConfig
from groundscribe.llm.target import ModelTarget
from groundscribe.prompts import PromptStore, RenderedPrompt
from groundscribe.provenance import models
from groundscribe.provenance.enums import InvocationOutcome, RetryType
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.schemas import EffectiveRequest, Message, TokenUsage


class GenerationFailed(Exception):
    """A model call could not be completed.

    Carries the attempts so a caller (and a human) can see *how* it failed
    without going back to the database; ``error_type`` is the outcome of the
    attempt that ended it.
    """

    def __init__(
        self,
        *,
        call_key: str,
        error_type: str,
        reason: str,
        attempts: tuple[models.ModelInvocation, ...],
    ) -> None:
        super().__init__(f"{call_key}: {reason}")
        self.call_key = call_key
        self.error_type = error_type
        self.reason = reason
        self.attempts = attempts


class RepairRung(StrEnum):
    """One step of the structured-output repair ladder."""

    FEEDBACK_RETRY = "feedback_retry"
    CONSTRAINED_REPAIR = "constrained_repair"


#: Which retry type each rung records. Fixed here rather than at the call sites
#: so the ladder and the provenance vocabulary cannot drift apart.
RUNG_RETRY_TYPES: dict[RepairRung, RetryType] = {
    RepairRung.FEEDBACK_RETRY: RetryType.INVALID_SCHEMA,
    RepairRung.CONSTRAINED_REPAIR: RetryType.CONTENT_REPAIR,
}


class RepairPolicy(BaseModel):
    """The ladder, versioned, and the templates it speaks through."""

    model_config = ConfigDict(frozen=True)

    version: str = "1"
    ladder: tuple[RepairRung, ...] = (
        RepairRung.FEEDBACK_RETRY,
        RepairRung.CONSTRAINED_REPAIR,
    )
    feedback_template_id: str = "repair_feedback"
    repair_template_id: str = "repair"
    #: What tells a model the schema when the endpoint cannot enforce one.
    prompted_template_id: str = "json_schema_instructions"
    #: Hard stop, whatever the ladder and the retry policy say between them. A
    #: loop that cannot terminate is worse than a call that fails.
    max_total_attempts: int = 8


class _Form(StrEnum):
    """Which request shape the next attempt should send."""

    ORIGINAL = auto()
    FEEDBACK = auto()
    REPAIR = auto()


def _total_usage(attempts: Sequence[models.ModelInvocation]) -> TokenUsage:
    """What every attempt consumed, including the ones that failed.

    Summed from the records rather than tracked alongside them, so the total
    cannot drift from what was stored.
    """
    return TokenUsage(
        input_tokens=sum(call.input_tokens for call in attempts),
        output_tokens=sum(call.output_tokens for call in attempts),
    )


@dataclass(frozen=True)
class GenerationResult[T: BaseModel]:
    """A completed structured generation: the validated value and how it was produced."""

    value: T
    invocation: models.ModelInvocation
    attempts: tuple[models.ModelInvocation, ...]
    request: EffectiveRequest = field(repr=False)

    @property
    def usage(self) -> TokenUsage:
        return _total_usage(self.attempts)


@dataclass(frozen=True)
class TextResult:
    """A completed unstructured generation: the text and how it was produced."""

    text: str
    invocation: models.ModelInvocation
    attempts: tuple[models.ModelInvocation, ...]
    request: EffectiveRequest = field(repr=False)

    @property
    def usage(self) -> TokenUsage:
        return _total_usage(self.attempts)


@dataclass(frozen=True)
class _Transport:
    """How one transport failure is classified into the record vocabulary."""

    outcome: InvocationOutcome
    retry_type: RetryType


#: Checked in order; the first matching exception type wins. A network failure
#: records as a provider error because the outcome vocabulary has no network
#: member — the *retry* type keeps the distinction that matters.
_TRANSPORT_CLASSES: tuple[tuple[type[LLMError], _Transport], ...] = (
    (LLMTimeoutError, _Transport(InvocationOutcome.TIMEOUT, RetryType.NETWORK)),
    (LLMRateLimitError, _Transport(InvocationOutcome.RATE_LIMITED, RetryType.RATE_LIMIT)),
    (LLMNetworkError, _Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.NETWORK)),
    (LLMProviderError, _Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.PROVIDER_ERROR)),
)


@dataclass
class _Call:
    """One generation in flight: where it goes and the attempts made so far.

    Mutable on purpose. The chain of attempts — which one the next is a child
    of, and why — is the state both kinds of generation thread through the same
    send-and-record steps.
    """

    operation: models.Operation
    target: ModelTarget
    call_key: str
    schema_name: str | None = None
    attempts: list[models.ModelInvocation] = field(default_factory=list)
    parent: models.ModelInvocation | None = None
    retry_type: RetryType | None = None
    transport_failures: int = 0

    def failed(self, error_type: str, reason: str) -> GenerationFailed:
        """The failure to raise, carrying every attempt made.

        Returned rather than raised so the call site reads ``raise
        call.failed(…)`` and the traceback starts where the decision was made.
        """
        return GenerationFailed(
            call_key=self.call_key,
            error_type=error_type,
            reason=reason,
            attempts=tuple(self.attempts),
        )


class StructuredGenerator:
    """Renders, calls, validates, repairs and records model calls."""

    def __init__(
        self,
        *,
        recorder: ProvenanceRecorder,
        prompts: PromptStore,
        repair_policy: RepairPolicy | None = None,
    ) -> None:
        self._recorder = recorder
        self._prompts = prompts
        self._repair = repair_policy or RepairPolicy()

    async def generate[T: BaseModel](
        self,
        operation: models.Operation,
        target: ModelTarget,
        *,
        template_id: str,
        variables: dict[str, Any],
        schema: type[T],
        template_version: str | None = None,
        call_key: str | None = None,
    ) -> GenerationResult[T]:
        """Ask ``target`` for a value of ``schema``.

        Raises :class:`GenerationFailed` when the ladder is exhausted, the
        provider refuses, the answer is cut off, or transport retries run out —
        never a partly-valid value.

        ``call_key`` labels the call site and defaults to the template id.
        """
        call = _Call(operation, target, call_key or template_id, schema.__name__)
        runtime = target.runtime_config()
        rendered = self._prompts.render(template_id, variables, version=template_version)
        output_schema = schema.model_json_schema()
        if runtime.structured_output_mode is StructuredOutputMode.PROMPTED:
            rendered = self._with_schema_instructions(rendered, schema, output_schema)

        rungs = self._repair.ladder
        rung_index = 0
        form = _Form.ORIGINAL
        errors: list[str] = []
        rejected_output = ""

        while True:
            request = self._build_request(
                form=form,
                rendered=rendered,
                schema=schema,
                output_schema=output_schema,
                runtime=runtime,
                errors=errors,
                rejected_output=rejected_output,
            )
            response, started_at = await self._send(call, request, runtime)
            raw = response.raw_text
            self._refuse_if_refused(call, request, response, started_at)

            attempted = _evaluate(raw, schema, truncated=response.truncated)
            errors = attempted.errors
            invocation = self._record(
                call,
                request,
                attempted.outcome,
                raw,
                "; ".join(errors) or None,
                usage=response.usage,
                parsed=attempted.parsed,
                started_at=started_at,
            )
            if attempted.value is not None:
                return GenerationResult(
                    value=attempted.value,
                    invocation=invocation,
                    attempts=tuple(call.attempts),
                    request=request,
                )
            # A truncated answer is recorded, then escalated — never repaired.
            # Every rung asks the same model for the same answer under the same
            # ceiling, so climbing the ladder spends a whole generation, twice
            # more, to arrive at the same sentence.
            exhausted = (
                attempted.outcome is InvocationOutcome.TRUNCATED
                or rung_index >= len(rungs)
                or len(call.attempts) >= self._repair.max_total_attempts
            )
            if exhausted:
                raise call.failed(attempted.outcome.value, "; ".join(errors))

            rung = rungs[rung_index]
            rung_index += 1
            call.parent, call.retry_type = invocation, RUNG_RETRY_TYPES[rung]
            form = _Form.FEEDBACK if rung is RepairRung.FEEDBACK_RETRY else _Form.REPAIR
            rejected_output = raw

    async def generate_text(
        self,
        operation: models.Operation,
        target: ModelTarget,
        *,
        template_id: str,
        variables: dict[str, Any],
        template_version: str | None = None,
        call_key: str | None = None,
    ) -> TextResult:
        """Ask ``target`` for prose, recorded the way a structured call is.

        There is nothing to validate, so there is no ladder: transport failures
        are retried under the client's policy, and a refusal or a cut-off answer
        raises :class:`GenerationFailed`.
        """
        call = _Call(operation, target, call_key or template_id)
        runtime = target.runtime_config(structured_output_mode=StructuredOutputMode.NONE)
        rendered = self._prompts.render(template_id, variables, version=template_version)
        request = rendered.to_effective_request(provider_config=runtime.as_provider_config())

        response, started_at = await self._send(call, request, runtime)
        self._refuse_if_refused(call, request, response, started_at)
        text = response.raw_text
        if response.truncated:
            self._record(
                call,
                request,
                InvocationOutcome.TRUNCATED,
                text,
                _TRUNCATED_MESSAGE,
                usage=response.usage,
                started_at=started_at,
            )
            raise call.failed(InvocationOutcome.TRUNCATED.value, _TRUNCATED_MESSAGE)
        invocation = self._record(
            call,
            request,
            InvocationOutcome.ACCEPTED,
            text,
            usage=response.usage,
            started_at=started_at,
        )
        return TextResult(
            text=text, invocation=invocation, attempts=tuple(call.attempts), request=request
        )

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------

    async def _send(
        self, call: _Call, request: EffectiveRequest, runtime: RuntimeConfig
    ) -> tuple[LLMResponse, datetime]:
        """Send one request, retrying transport failures, and return the answer.

        Each failed send is recorded as an attempt of its own before the next is
        made. Gives up — by raising :class:`GenerationFailed` — when the retry
        policy is spent, the attempt ceiling is reached, or the provider refused
        the schema itself.
        """
        while True:
            started_at = self._recorder.clock()
            try:
                response = await call.target.client.complete(
                    self._llm_request(call, request, runtime)
                )
            except LLMError as exc:
                transport = _classify_transport(exc)
                invocation = self._record(
                    call, request, transport.outcome, "", str(exc), started_at=started_at
                )
                if isinstance(exc, LLMSchemaRejected):
                    # Recorded, then escalated — never retried, for the reason a
                    # truncated response is not: every rung re-sends the schema
                    # the provider just refused.
                    raise call.failed(transport.outcome.value, _schema_reason(exc)) from exc
                call.transport_failures += 1
                spent = (
                    call.transport_failures >= runtime.retry_policy.max_attempts
                    or len(call.attempts) >= self._repair.max_total_attempts
                )
                if spent:
                    raise call.failed(transport.outcome.value, str(exc)) from exc
                await _wait(runtime.retry_policy, call.transport_failures)
                call.parent, call.retry_type = invocation, transport.retry_type
                continue
            return response, started_at

    def _refuse_if_refused(
        self,
        call: _Call,
        request: EffectiveRequest,
        response: LLMResponse,
        started_at: datetime,
    ) -> None:
        """Record a refusal and stop.

        Not retried: a refusal is a deliberate provider decision, and looping on
        it burns budget to arrive at the same human.
        """
        if response.refusal is None:
            return
        self._record(
            call,
            request,
            InvocationOutcome.REFUSED,
            response.raw_text,
            response.refusal,
            usage=response.usage,
            started_at=started_at,
        )
        raise call.failed(InvocationOutcome.REFUSED.value, response.refusal)

    # ------------------------------------------------------------------
    # Request construction
    # ------------------------------------------------------------------

    def _with_schema_instructions(
        self, rendered: RenderedPrompt, schema: type[BaseModel], output_schema: dict[str, Any]
    ) -> RenderedPrompt:
        """The same rendering, with the schema spelled out at the end of its prompt.

        Used when the endpoint cannot enforce a schema: the instructions are then
        the only constraint there is. Appended to the user message rather than
        sent as one of their own, so the request keeps the shape the template
        gave it.
        """
        instructions = self._prompts.render(
            self._repair.prompted_template_id,
            {
                "schema_name": schema.__name__,
                "output_schema": json.dumps(output_schema, indent=2, sort_keys=True),
            },
        ).rendered_prompt
        body = f"{rendered.rendered_prompt.rstrip()}\n\n{instructions}"
        # A rendering always ends with the user message built from its prompt.
        messages = (*rendered.messages[:-1], Message(role="user", content=body))
        return rendered.model_copy(update={"rendered_prompt": body, "messages": messages})

    def _build_request(
        self,
        *,
        form: _Form,
        rendered: RenderedPrompt,
        schema: type[BaseModel],
        output_schema: dict[str, Any],
        runtime: RuntimeConfig,
        errors: Sequence[str],
        rejected_output: str,
    ) -> EffectiveRequest:
        """Build the effective request for the next attempt."""
        provider_config = runtime.as_provider_config()
        if form is _Form.REPAIR:
            repair = self._prompts.render(
                self._repair.repair_template_id,
                {
                    "schema_name": schema.__name__,
                    "output_schema": json.dumps(output_schema, indent=2, sort_keys=True),
                    "previous_output": rejected_output,
                    "validation_errors": list(errors),
                },
            )
            return repair.to_effective_request(
                provider_config=provider_config, output_schema=output_schema
            )

        extra: tuple[Message, ...] = ()
        if form is _Form.FEEDBACK:
            feedback = self._prompts.render(
                self._repair.feedback_template_id, {"validation_errors": list(errors)}
            )
            extra = (Message(role="user", content=feedback.rendered_prompt),)

        return rendered.to_effective_request(
            provider_config=provider_config,
            output_schema=output_schema,
            extra_messages=extra,
        )

    def _llm_request(
        self, call: _Call, request: EffectiveRequest, runtime: RuntimeConfig
    ) -> LLMRequest:
        """The live request. Unredacted on purpose — redaction is a *storage* rule.

        ``prompt`` is deliberately not set. ``request.messages`` already ends with
        the user message built from ``rendered_prompt``, and every adapter sends
        the messages *and then* appends ``prompt`` — so setting both would put the
        whole body on the wire twice.
        """
        return LLMRequest(
            call_key=call.call_key,
            schema_name=call.schema_name,
            messages=tuple(request.messages),
            output_schema=request.output_schema,
            runtime=runtime,
        )

    # ------------------------------------------------------------------
    # Recording
    # ------------------------------------------------------------------

    def _record(
        self,
        call: _Call,
        request: EffectiveRequest,
        outcome: InvocationOutcome,
        raw: str,
        error: str | None = None,
        *,
        usage: TokenUsage | None = None,
        parsed: dict[str, Any] | None = None,
        started_at: datetime | None = None,
    ) -> models.ModelInvocation:
        """Write one invocation, failed attempts included, onto the call's chain."""
        invocation = self._recorder.record_model_invocation(
            call.operation,
            request=request,
            api_type=call.target.api_type,
            model=call.target.model,
            outcome=outcome,
            raw_response=raw or None,
            parsed_response=parsed,
            parent=call.parent,
            retry_type=call.retry_type,
            usage=usage,
            error_message=error,
            model_connection_id=call.target.connection_id,
            started_at=started_at,
        )
        call.attempts.append(invocation)
        return invocation


async def _wait(policy: RetryPolicy, attempt: int) -> None:
    """Pause before re-sending, doubling each time.

    Doubling rather than a flat wait, because the two things being retried want
    different patience. A dropped connection clears in a moment; a rate limit
    does not. Neither is fixed by trying again in zero seconds, and the first
    retry is still prompt.

    Zero stays the default so the suite stays fast and deterministic. It is a
    *test* default, not a recommendation.
    """
    if policy.backoff_seconds <= 0:
        return
    await asyncio.sleep(policy.backoff_seconds * (2 ** (attempt - 1)))


def _classify_transport(exc: LLMError) -> _Transport:
    """Map a provider-neutral failure onto the record vocabulary."""
    for error_type, transport in _TRANSPORT_CLASSES:
        if isinstance(exc, error_type):
            return transport
    return _Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.PROVIDER_ERROR)


#: What a person is told when an answer did not fit in its budget.
#:
#: It names the setting because that is the whole fix, and because the message it
#: replaces — "response is not valid JSON: unterminated string" — sends a reader
#: to the prompt, the schema and the model before they think to look at a number.
_TRUNCATED_MESSAGE = (
    "the model stopped because it reached the output budget for this call, so the "
    "answer is cut off and cannot be used. Raise the maximum output tokens for "
    "this model connection, or give the call less to produce."
)


def _schema_reason(exc: LLMSchemaRejected) -> str:
    """The provider's complaint, with what to do about it attached."""
    return (
        f"{exc}. The endpoint refused the schema itself, so no model read the prompt and "
        "retrying cannot help. Use a structured-output mode this endpoint supports "
        "(JSON mode or prompted) for this model connection."
    )


@dataclass(frozen=True)
class _Attempted[T: BaseModel]:
    """What one response turned out to be, before anything is recorded.

    Keeps parsing and validation off the ladder's control flow: the loop then
    reads as "what happened, record it, decide the next rung".
    """

    outcome: InvocationOutcome
    parsed: dict[str, Any] | None
    value: T | None
    errors: list[str]


def _evaluate[T: BaseModel](raw: str, schema: type[T], *, truncated: bool = False) -> _Attempted[T]:
    """Parse and validate one response body, keeping every failure as data.

    ``truncated`` is the provider's own account of why it stopped, and it only
    changes the reading of a body that failed to parse: a model that closed its
    object before running out of room produced a usable answer, whatever the stop
    reason said, and rejecting it over a flag would throw away finished work.
    """
    parsed, parse_error = _parse(raw)
    if parsed is None:
        if truncated:
            return _Attempted(InvocationOutcome.TRUNCATED, None, None, [_TRUNCATED_MESSAGE])
        return _Attempted(
            InvocationOutcome.INVALID_JSON, None, None, [parse_error or "unparseable response"]
        )
    try:
        value = schema.model_validate(parsed)
    except ValidationError as exc:
        return _Attempted(
            InvocationOutcome.INVALID_SCHEMA, parsed, None, format_validation_errors(exc)
        )
    return _Attempted(InvocationOutcome.ACCEPTED, parsed, value, [])


#: A reply wrapped in a Markdown code fence, with or without a language tag.
_FENCED = re.compile(r"\A```[A-Za-z0-9_-]*[ \t]*\r?\n(?P<body>.*?)\r?\n?```\Z", re.DOTALL)


def strip_code_fence(raw: str) -> str:
    """The reply without a code fence around it, if it had one.

    A model told to return JSON and nothing else very often returns it fenced,
    and under the prompted mode nothing but the instruction stands in its way.
    The fence says nothing about the value inside, so it is removed before
    parsing rather than spent a repair round on.
    """
    stripped = raw.strip()
    match = _FENCED.match(stripped)
    return match.group("body").strip() if match else stripped


def _parse(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    """Parse a response body, returning the failure rather than raising it.

    An unparseable body is data about the model, not an exception in this
    program: it has to be recorded before anything else happens to it.
    """
    try:
        loaded = json.loads(strip_code_fence(raw))
    except json.JSONDecodeError as exc:
        return None, f"response is not valid JSON: {exc}"
    if not isinstance(loaded, dict):
        return None, f"response is not a JSON object but {type(loaded).__name__}"
    return loaded, None


def format_validation_errors(exc: ValidationError) -> list[str]:
    """Validation failures as feedback a model can act on.

    Locations are joined with dots and the message is kept verbatim, because this
    text is fed back to the model on the repair path — a stringified exception
    object is not something a model can correct against.
    """
    return [
        f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}" for error in exc.errors()
    ]


__all__ = [
    "GenerationFailed",
    "GenerationResult",
    "RepairPolicy",
    "RepairRung",
    "StructuredGenerator",
    "TextResult",
    "format_validation_errors",
    "strip_code_fence",
]
