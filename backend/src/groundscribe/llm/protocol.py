"""The narrow internal LLM interface.

Provider types must never leak into the rest of the application. Everything
therefore depends on this module — a request shape, a response shape, and a
protocol with four members — and on nothing a provider ships. The adapters
translate; everyone else programs against the protocol.

Capabilities are expressed through the shape of one request rather than as a
method each: a request carrying an ``output_schema`` is structured generation,
one carrying ``tools`` is tool calling, and one carrying neither is text
generation.

``Message``, ``ToolDefinition`` and ``TokenUsage`` come from the provenance
schemas rather than being redefined: they are the same value objects the
recorder stores, and two definitions would let the sent request and the recorded
request drift.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.provenance.schemas import Message, TokenUsage, ToolDefinition

__all__ = [
    "LENGTH_STOP",
    "LLMClient",
    "LLMRequest",
    "LLMResponse",
    "ProviderMetadata",
    "RetryPolicy",
    "RuntimeConfig",
    "StreamChunk",
    "TokenUsage",
    "ToolCall",
    "request_timeout",
]


class ProviderMetadata(BaseModel):
    """Who answered, and with which build.

    ``model`` is the *exact* model id as the provider names it, not an alias:
    aliases move, and a record that says "the latest model" explains nothing six
    months later.
    """

    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    model_revision: str | None = None
    api_version: str | None = None
    client_version: str | None = None


class RetryPolicy(BaseModel):
    """How many times a *transport* failure may be retried, and how patiently.

    Versioned because it is a policy: "why did this call give up after two
    attempts?" is only answerable if the record names the policy that decided so.

    ``backoff_seconds`` defaults to zero, which keeps tests deterministic; a
    deployment sets a real value.
    """

    model_config = ConfigDict(frozen=True)

    version: str = "1"
    max_attempts: int = Field(default=3, ge=1)
    backoff_seconds: float = Field(default=0.0, ge=0.0)


class RuntimeConfig(BaseModel):
    """Everything that shapes a call, captured with the call.

    Exhaustive on purpose: a replay that reproduces the prompt but not the
    temperature, the seed or the structured-output mode is not a replay.
    """

    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    model_revision: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    seed: int | None = None
    max_output_tokens: int | None = None
    #: How much of the model's context window this call may use. On a locally
    #: hosted model it is a decision, not a property of the model: the window is
    #: allocated per call, and a server that truncates silently above it answers
    #: about material the model was never shown.
    context_window: int | None = None
    reasoning_effort: str | None = None
    structured_output_mode: StructuredOutputMode = StructuredOutputMode.NATIVE_SCHEMA
    tool_choice: str | None = None
    stop_sequences: tuple[str, ...] = ()
    api_version: str | None = None
    client_version: str | None = None
    timeout_seconds: float | None = None
    retry_policy: RetryPolicy = RetryPolicy()

    def as_provider_config(self) -> dict[str, Any]:
        """The JSON-safe form stored in an effective request's provider config."""
        return self.model_dump(mode="json")


def request_timeout(request: LLMRequest, default: float) -> float:
    """How long this call may take: the request's number, or the client's default.

    A request that names no timeout gets the client's: a call nobody has thought
    about should not be able to hold a connection open indefinitely by omission.
    """
    runtime = request.runtime
    if runtime is None or runtime.timeout_seconds is None:
        return default
    return runtime.timeout_seconds


#: What the supported providers call "I stopped because the budget ran out".
#: Named once so the agreement between adapters is a stated fact.
LENGTH_STOP = "length"


class ToolCall(BaseModel):
    """A tool the model asked to run, as the model asked for it.

    ``arguments`` are the model's own, un-normalised: what it *asked* for is the
    evidence, and normalising would hide a malformed request.
    """

    model_config = ConfigDict(frozen=True)

    call_id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMRequest(BaseModel):
    """One call, as handed to a client (post-render).

    Frozen: a recorded request must reflect exactly what was sent.

    ``call_key`` is an opaque label naming the call site. The deterministic fake
    looks up its scripted outcomes by it. It is not part of the effective
    request, because it says nothing about what the model was asked.

    ``prompt`` and ``messages`` are two spellings of the same thing and a request
    carries **one** of them: every adapter sends ``messages`` and then appends
    ``prompt``, so a request setting both sends its body twice. Read either
    through :meth:`user_text`.
    """

    model_config = ConfigDict(frozen=True)

    call_key: str
    prompt: str = ""
    schema_name: str | None = None
    messages: tuple[Message, ...] = ()
    tools: tuple[ToolDefinition, ...] = ()
    output_schema: dict[str, Any] | None = None
    runtime: RuntimeConfig | None = None

    def user_text(self) -> str:
        """What the model was asked: the last user message, else ``prompt``."""
        for message in reversed(self.messages):
            if str(message.role) == "user":
                return message.content
        return self.prompt


class LLMResponse(BaseModel):
    """What a client returned, before anything has been validated.

    Deliberately permissive: an unparseable body, a refusal and a tool call are
    all *successful* calls that produced no usable structured result, and each
    has to survive into the record rather than being raised away.

    ``output`` is the convenience form for scripted answers; ``text`` is what the
    provider actually emitted.
    """

    output: dict[str, Any] = Field(default_factory=dict)
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    refusal: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    #: Why the provider stopped generating, in the provider's own word. Kept
    #: verbatim rather than normalised to a flag, because it is evidence.
    stop_reason: str | None = None

    @property
    def raw_text(self) -> str:
        """The body as emitted, falling back to the scripted structured form."""
        if self.text:
            return self.text
        if self.output:
            return json.dumps(self.output, sort_keys=True, separators=(",", ":"))
        return ""

    @property
    def truncated(self) -> bool:
        """Whether the provider stopped because the output budget ran out.

        The difference between a model that answered badly and one that was cut
        off: only the second is fixed by a larger budget, and only the first is
        worth another attempt.
        """
        return self.stop_reason == LENGTH_STOP


class StreamChunk(BaseModel):
    """One incremental piece of a streamed response.

    Usage arrives on the final chunk for most providers, so it is optional here
    rather than repeated on every chunk.
    """

    model_config = ConfigDict(frozen=True)

    text: str = ""
    usage: TokenUsage | None = None


@runtime_checkable
class LLMClient(Protocol):
    """The only LLM surface the rest of groundscribe may depend on.

    Runtime-checkable so conformance is asserted in tests as well as by mypy.
    """

    @property
    def metadata(self) -> ProviderMetadata:
        """Provider, exact model id and client build behind this instance."""
        ...

    @property
    def retry_policy(self) -> RetryPolicy:
        """The transport-retry policy this client was configured with."""
        ...

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Make one call. Raises :mod:`groundscribe.llm.errors` on transport failure."""
        ...

    def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """Stream the same call incrementally."""
        ...
