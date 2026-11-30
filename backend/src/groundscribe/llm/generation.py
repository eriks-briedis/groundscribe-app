"""Generation and the structured-output repair ladder.

The one path to a model. It ties together the prompt store, the client protocol
and the provenance recorder so that a model call cannot go unrecorded or
unvalidated. Which model is not decided here: every call is handed a
:class:`~groundscribe.llm.target.ModelTarget`.

The ladder is the interesting part:

1. **feedback retry** — re-send the original request with the rejected answer
   and the validation errors appended. The model keeps its full task context,
   sees what it wrote, and is told what was wrong with it.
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
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum, auto
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, ValidationError

from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidRequestError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import LLMClient, LLMRequest, LLMResponse, RuntimeConfig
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


class GenerationCancelled(Exception):
    """The caller asked to stop while a streamed answer was arriving.

    ``text`` is what had arrived by then. The call is recorded as cancelled, with
    that text, before this is raised.
    """

    def __init__(self, text: str) -> None:
        super().__init__("the generation was cancelled while its answer was arriving")
        self.text = text


class _StreamBroken(LLMError):
    """A stream failed after some of its text had been delivered.

    Not retryable: sending the request again would deliver that text a second
    time to whoever is watching the first.
    """

    retryable: ClassVar[bool] = False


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


@dataclass
class _Streamed:
    """The text a streamed call has delivered so far."""

    pieces: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "".join(self.pieces)


@dataclass(frozen=True)
class Transport:
    """How one transport failure is classified into the record vocabulary."""

    outcome: InvocationOutcome
    retry_type: RetryType


#: Checked in order; the first matching exception type wins. A network failure
#: records as a provider error because the outcome vocabulary has no network
#: member — the *retry* type keeps the distinction that matters.
_TRANSPORT_CLASSES: tuple[tuple[type[LLMError], Transport], ...] = (
    (LLMTimeoutError, Transport(InvocationOutcome.TIMEOUT, RetryType.NETWORK)),
    (LLMRateLimitError, Transport(InvocationOutcome.RATE_LIMITED, RetryType.RATE_LIMIT)),
    (LLMNetworkError, Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.NETWORK)),
    (LLMProviderError, Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.PROVIDER_ERROR)),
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
    timeouts: int = 0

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
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._recorder = recorder
        self._prompts = prompts
        self._repair = repair_policy or RepairPolicy()
        #: How a wait between retries is spent. A test hands in a recorder and
        #: asserts the waits without waiting them.
        self._sleep = sleep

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
            await self._refuse_if_refused(call, request, response, started_at)

            attempted = _evaluate(raw, schema, truncated=response.truncated)
            errors = attempted.errors
            invocation = await self._record(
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
        on_text: Callable[[str], None] | None = None,
        cancelled: Callable[[], bool] | None = None,
    ) -> TextResult:
        """Ask ``target`` for prose, recorded the way a structured call is.

        There is nothing to validate, so there is no ladder: transport failures
        are retried under the client's policy, and a refusal, a cut-off answer
        or an empty one raises :class:`GenerationFailed`. An empty answer is a
        failure rather than a result because nothing downstream can use it, and
        accepting it would put a blank where a person asked for a draft.

        With ``on_text`` the answer is streamed and each piece of text is passed
        to it as it arrives; the result, the record and the failures are those
        of the call without it. A stream the endpoint refuses before any text
        came (it does not stream, or rejects the request) is asked for once more
        without streaming, and the whole text is then passed to ``on_text`` in
        one piece. A stream that fails after text came is a failure: asking
        again would show that text twice.

        ``cancelled`` is asked between the pieces of a stream. When it says
        true the stream is closed, the call is recorded as cancelled and
        :class:`GenerationCancelled` is raised. It has no effect without
        ``on_text``.
        """
        call = _Call(operation, target, call_key or template_id)
        runtime = target.runtime_config(structured_output_mode=StructuredOutputMode.NONE)
        rendered = self._prompts.render(template_id, variables, version=template_version)
        request = rendered.to_effective_request(provider_config=runtime.as_provider_config())

        if on_text is None:
            response, started_at = await self._send(call, request, runtime)
        else:
            response, started_at = await self._send_streamed(
                call, request, runtime, on_text, cancelled
            )
        await self._refuse_if_refused(call, request, response, started_at)
        text = response.raw_text
        if response.truncated:
            await self._record(
                call,
                request,
                InvocationOutcome.TRUNCATED,
                text,
                _TRUNCATED_MESSAGE,
                usage=response.usage,
                started_at=started_at,
            )
            raise call.failed(InvocationOutcome.TRUNCATED.value, _TRUNCATED_MESSAGE)
        if not text.strip():
            await self._record(
                call,
                request,
                InvocationOutcome.PROVIDER_ERROR,
                text,
                _EMPTY_MESSAGE,
                usage=response.usage,
                started_at=started_at,
            )
            raise call.failed(InvocationOutcome.PROVIDER_ERROR.value, _EMPTY_MESSAGE)
        invocation = await self._record(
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
        self,
        call: _Call,
        request: EffectiveRequest,
        runtime: RuntimeConfig,
        exchange: Callable[[LLMRequest], Awaitable[LLMResponse]] | None = None,
    ) -> tuple[LLMResponse, datetime]:
        """Send one request, retrying transport failures, and return the answer.

        Each failed send is recorded as an attempt of its own before the next is
        made. Gives up — by raising :class:`GenerationFailed` — when the failure
        is one that cannot end differently, the retry policy is spent, or the
        attempt ceiling is reached.

        What is retried, and how often:

        * A refused request (400, 401, 403, 404, 422, a rejected schema) —
          never. It would be refused identically.
        * A connection that failed, a rate limit, a 5xx — up to the policy's
          ``max_attempts``, waiting between tries.
        * A read timeout — at most ``max_timeout_retries`` times (once, by
          default). The request was sent, so the provider may have run the
          whole generation and billed for it; each retry can pay for the same
          work again, and a model too slow for the timeout stays too slow.

        ``exchange`` is how one request is made; the client's ``complete`` unless
        a caller reads the answer some other way.
        """
        exchange = exchange or call.target.client.complete
        while True:
            started_at = self._recorder.clock()
            try:
                response = await exchange(self._llm_request(call, request, runtime))
            except GenerationCancelled as stopped:
                await self._record(
                    call,
                    request,
                    InvocationOutcome.CANCELLED,
                    stopped.text,
                    _CANCELLED_MESSAGE,
                    started_at=started_at,
                )
                raise
            except LLMError as exc:
                transport = classify_transport(exc)
                invocation = await self._record(
                    call, request, transport.outcome, "", str(exc), started_at=started_at
                )
                if not exc.retryable:
                    # Recorded, then escalated — never retried. A refused schema
                    # is re-sent by every rung, and a rejected key or an unknown
                    # model is refused the same way however often it is asked.
                    reason = _schema_reason(exc) if isinstance(exc, LLMSchemaRejected) else str(exc)
                    raise call.failed(transport.outcome.value, reason) from exc
                policy = runtime.retry_policy
                call.transport_failures += 1
                if isinstance(exc, LLMTimeoutError):
                    call.timeouts += 1
                spent = (
                    call.transport_failures >= policy.max_attempts
                    or call.timeouts > policy.max_timeout_retries
                    or len(call.attempts) >= self._repair.max_total_attempts
                )
                if spent:
                    raise call.failed(transport.outcome.value, str(exc)) from exc
                await self._wait(
                    policy.wait_seconds(
                        call.transport_failures,
                        retry_after=exc.retry_after if isinstance(exc, LLMRateLimitError) else None,
                    )
                )
                call.parent, call.retry_type = invocation, transport.retry_type
                continue
            return response, started_at

    async def _send_streamed(
        self,
        call: _Call,
        request: EffectiveRequest,
        runtime: RuntimeConfig,
        on_text: Callable[[str], None],
        cancelled: Callable[[], bool] | None,
    ) -> tuple[LLMResponse, datetime]:
        """:meth:`_send` with the answer read as a stream and handed on as it arrives.

        Failures before any text came are retried as :meth:`_send` retries them.
        An endpoint that refuses to stream gets the request once more without
        it, recorded as a retry of the refused stream.
        """
        streamed = _Streamed()

        async def read(sent: LLMRequest) -> LLMResponse:
            return await _read_stream(call.target.client, sent, streamed, on_text, cancelled)

        try:
            return await self._send(call, request, runtime, read)
        except GenerationFailed as failure:
            if streamed.pieces or not _streaming_refused(failure.__cause__):
                raise
        call.parent, call.retry_type = call.attempts[-1], RetryType.PROVIDER_ERROR
        response, started_at = await self._send(call, request, runtime)
        if response.raw_text:
            on_text(response.raw_text)
        return response, started_at

    async def _wait(self, seconds: float) -> None:
        """Pause before re-sending.

        Looked up at call time rather than bound at construction, so the default
        is whatever ``asyncio.sleep`` is when the wait happens.
        """
        if seconds > 0:
            await (self._sleep or asyncio.sleep)(seconds)

    async def _refuse_if_refused(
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
        await self._record(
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
        instructions = render_schema_instructions(
            self._prompts,
            schema_name=schema.__name__,
            output_schema=output_schema,
            template_id=self._repair.prompted_template_id,
        )
        body = append_schema_instructions(rendered.rendered_prompt, instructions)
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
            if rejected_output.strip():
                # The model's own answer goes back as its turn, so the errors
                # that follow are about something it can see. Without it the
                # feedback names fields of a reply the model no longer has. An
                # empty reply is left out: there is nothing to show, and an
                # empty turn is itself refused by some endpoints.
                extra = (Message(role="assistant", content=rejected_output), *extra)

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

    async def _record(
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
        """Write one invocation, failed attempts included, onto the call's chain.

        In a thread: the write waits for the database, and the loop must not.
        """
        invocation = await asyncio.to_thread(
            self._recorder.record_model_invocation,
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


#: The template that tells a model the schema when nothing else enforces it.
PROMPTED_TEMPLATE_ID = RepairPolicy().prompted_template_id


def render_schema_instructions(
    prompts: PromptStore,
    *,
    schema_name: str,
    output_schema: dict[str, Any],
    template_id: str = PROMPTED_TEMPLATE_ID,
) -> str:
    """The words that stand in for a schema the endpoint cannot enforce.

    A function of its own so that anything which needs to know how a model
    behaves under the prompted mode — the connection test, above all — sends
    exactly the text a real generation sends, rather than a paraphrase of it.
    """
    return prompts.render(
        template_id,
        {
            "schema_name": schema_name,
            "output_schema": json.dumps(output_schema, indent=2, sort_keys=True),
        },
    ).rendered_prompt


def append_schema_instructions(prompt: str, instructions: str) -> str:
    """A prompt with the schema instructions placed after it."""
    return f"{prompt.rstrip()}\n\n{instructions}"


async def _read_stream(
    client: LLMClient,
    request: LLMRequest,
    streamed: _Streamed,
    on_text: Callable[[str], None],
    cancelled: Callable[[], bool] | None,
) -> LLMResponse:
    """One streamed request, read to its end and put back together as a response.

    Each piece of text goes to ``on_text`` and to ``streamed``. What the last
    chunk carries (usage, stop reason, refusal) is what a plain call reports.
    """
    usage = TokenUsage()
    stop_reason: str | None = None
    refusal: str | None = None
    chunks = client.stream(request)
    try:
        async for chunk in chunks:
            if cancelled is not None and cancelled():
                raise GenerationCancelled(streamed.text)
            if chunk.text:
                streamed.pieces.append(chunk.text)
                on_text(chunk.text)
            if chunk.usage is not None:
                usage = chunk.usage
            stop_reason = chunk.stop_reason or stop_reason
            refusal = chunk.refusal or refusal
    except LLMError as exc:
        if not streamed.pieces:
            raise
        raise _StreamBroken(
            f"the stream broke after {len(streamed.text)} characters had arrived: {exc}"
        ) from exc
    finally:
        if isinstance(chunks, AsyncGenerator):
            await chunks.aclose()
    return LLMResponse(text=streamed.text, usage=usage, stop_reason=stop_reason, refusal=refusal)


def _streaming_refused(exc: BaseException | None) -> bool:
    """Whether the endpoint turned the streamed request down, so a plain one may be accepted.

    A refused request (400, 422, 405 and their kin) says nothing about the
    plain form of it. A rejected key, an unknown model and a wrong address are
    refused whichever way the request is made, so asking again would only
    repeat the refusal.
    """
    return isinstance(exc, LLMInvalidRequestError) and not isinstance(
        exc, LLMAuthenticationError | LLMNotFoundError
    )


def classify_transport(exc: LLMError) -> Transport:
    """Map a provider-neutral failure onto the record vocabulary."""
    for error_type, transport in _TRANSPORT_CLASSES:
        if isinstance(exc, error_type):
            return transport
    return Transport(InvocationOutcome.PROVIDER_ERROR, RetryType.PROVIDER_ERROR)


#: What a person is told when an answer did not fit in the room the model had to answer.
#:
#: It names what they can do, and only that: the message it replaces, "response is not
#: valid JSON: unterminated string", sends a reader to the prompt, the schema and the
#: model before they think the answer simply ran out of room.
_TRUNCATED_MESSAGE = (
    "the model ran out of room to answer, so the answer is cut off and cannot be used. "
    "Try again, or shorten the article or the sources. If it keeps happening, choose a "
    "model that can write longer answers under Settings, Model connection."
)


#: Recorded on a call that was stopped on purpose while its answer was arriving.
_CANCELLED_MESSAGE = "the call was cancelled by its caller while the answer was arriving"


#: What a person is told when a call for prose came back with none.
_EMPTY_MESSAGE = (
    "the model returned an empty answer. A model that thinks before it answers may have "
    "used all its room before writing anything. Try again, or choose another model under "
    "Settings, Model connection."
)


def _schema_reason(exc: LLMSchemaRejected) -> str:
    """The provider's complaint, with what to do about it attached."""
    return (
        f"{exc}. The endpoint refused the schema itself, so no model read the prompt and "
        "trying again will not help. Check the endpoint and the model under Settings, "
        "Model connection, and run the connection test."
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
    except (ValueError, RecursionError) as exc:
        # Not only a syntax error: a number with thousands of digits is refused
        # as a ``ValueError``, and nesting a thousand levels deep overflows the
        # parser's stack. Each is a reply that cannot be used, and none may
        # leave here as an exception.
        return None, f"response is not valid JSON: {_brief(exc)}"
    if not isinstance(loaded, dict):
        return None, f"response is not a JSON object but {type(loaded).__name__}"
    return loaded, None


def _brief(exc: BaseException) -> str:
    """An exception as one short line, for feeding back to a model."""
    text = str(exc) or type(exc).__name__
    return text if len(text) <= 200 else f"{text[:200]}…"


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
    "PROMPTED_TEMPLATE_ID",
    "GenerationCancelled",
    "GenerationFailed",
    "GenerationResult",
    "RepairPolicy",
    "RepairRung",
    "StructuredGenerator",
    "TextResult",
    "Transport",
    "append_schema_instructions",
    "classify_transport",
    "format_validation_errors",
    "render_schema_instructions",
    "strip_code_fence",
]
