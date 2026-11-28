"""Deterministic fake LLM client for tests.

Fully scripted: every result is a response or an injected failure queued up
front, keyed by ``call_key``. Nothing is generated, so identical scripting always
yields identical outputs. Every request received is kept, including the ones
whose scripted outcome was a failure, so a test can assert on what was sent.
"""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import (
    LENGTH_STOP,
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    StreamChunk,
    TokenUsage,
)


class InjectableFailure(StrEnum):
    """The transport failures the fake can raise on demand.

    Content failures — an invalid body, a refusal, a cut-off answer — are absent
    on purpose: they are things a provider *returns*, and are scripted as
    responses.
    """

    TIMEOUT = "timeout"
    PROVIDER_ERROR = "provider_error"
    RATE_LIMIT = "rate_limit"
    SCHEMA_REJECTED = "schema_rejected"
    AUTHENTICATION = "authentication"


class LLMScriptError(Exception):
    """The fake was called for a key with no scripted result left.

    Deliberately *not* an :class:`~groundscribe.llm.errors.LLMError`: it means the
    test is wrong, not that a provider failed, and must never be retried.
    """


class InjectedFailureError(LLMError):
    """A scripted failure; carries the injected kind.

    Each kind has a subclass that also inherits the error a real adapter raises,
    so a test can assert on the injected kind while the code under test sees only
    the production taxonomy.
    """

    def __init__(self, failure: InjectableFailure) -> None:
        super().__init__(f"injected LLM failure: {failure.value}")
        self.failure = failure


class InjectedTimeoutError(InjectedFailureError, LLMTimeoutError):
    """An injected timeout."""


class InjectedRateLimitError(InjectedFailureError, LLMRateLimitError):
    """An injected rate limit."""


class InjectedProviderError(InjectedFailureError, LLMProviderError):
    """An injected provider error."""


class InjectedSchemaRejected(InjectedFailureError, LLMSchemaRejected):
    """An injected schema refusal."""


class InjectedAuthenticationError(InjectedFailureError, LLMAuthenticationError):
    """An injected key rejection."""


_ERRORS: dict[InjectableFailure, type[InjectedFailureError]] = {
    InjectableFailure.TIMEOUT: InjectedTimeoutError,
    InjectableFailure.RATE_LIMIT: InjectedRateLimitError,
    InjectableFailure.PROVIDER_ERROR: InjectedProviderError,
    InjectableFailure.SCHEMA_REJECTED: InjectedSchemaRejected,
    InjectableFailure.AUTHENTICATION: InjectedAuthenticationError,
}


@dataclass(frozen=True)
class _Step:
    """One scripted outcome: a response to return or a failure to raise."""

    outcome: LLMResponse | InjectableFailure


class FakeLLMClient:
    """A scripted, deterministic, recording stand-in for a real LLM client."""

    def __init__(
        self,
        *,
        provider: str = "fake",
        model: str = "fake-1",
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        self._scripts: dict[str, deque[_Step]] = {}
        self._received: list[LLMRequest] = []
        self._metadata = ProviderMetadata(
            provider=provider,
            model=model,
            model_revision="fake-rev",
            api_version="fake-v1",
            client_version="fake-client-1",
        )
        # No waiting between scripted failures unless a test asks for it: a
        # test double that slept would make every retry test slow for nothing.
        self._retry_policy = retry_policy or RetryPolicy(backoff_seconds=0.0)

    @property
    def metadata(self) -> ProviderMetadata:
        return self._metadata

    @property
    def retry_policy(self) -> RetryPolicy:
        return self._retry_policy

    def script_response(
        self, call_key: str, output: dict[str, Any], *, usage: TokenUsage | None = None
    ) -> None:
        """Queue a structured response to return for the next call to ``call_key``."""
        self._queue(call_key, LLMResponse(output=output, usage=usage or TokenUsage()))

    def script_text(self, call_key: str, text: str, *, usage: TokenUsage | None = None) -> None:
        """Queue a raw body, valid JSON or not.

        An unparseable body is a *successful* call whose result is unusable, so
        it is scripted as a response rather than as a failure.
        """
        self._queue(call_key, LLMResponse(text=text, usage=usage or TokenUsage()))

    def script_truncated(self, call_key: str, text: str) -> None:
        """Queue a body the provider stopped emitting when the budget ran out."""
        self._queue(call_key, LLMResponse(text=text, stop_reason=LENGTH_STOP))

    def script_refusal(self, call_key: str, reason: str) -> None:
        """Queue a provider refusal — a response, never an exception."""
        self._queue(call_key, LLMResponse(refusal=reason))

    def script_failure(self, call_key: str, failure: InjectableFailure) -> None:
        """Queue a transport failure to raise for the next call to ``call_key``."""
        self._scripts.setdefault(call_key, deque()).append(_Step(failure))

    def _queue(self, call_key: str, response: LLMResponse) -> None:
        self._scripts.setdefault(call_key, deque()).append(_Step(response))

    @property
    def received_requests(self) -> tuple[LLMRequest, ...]:
        """Every request received, in call order (including failed attempts)."""
        return tuple(self._received)

    @property
    def last_request(self) -> LLMRequest | None:
        """The most recently received request, or ``None`` if never called."""
        return self._received[-1] if self._received else None

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """Record the request, then return or raise its next scripted outcome."""
        self._received.append(request)
        steps = self._scripts.get(request.call_key)
        if not steps:
            raise LLMScriptError(
                f"no scripted result for call_key {request.call_key!r} "
                "(exhausted or never scripted)"
            )
        outcome = steps.popleft().outcome
        if isinstance(outcome, InjectableFailure):
            raise _ERRORS[outcome](outcome)
        return outcome

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """Stream the scripted outcome as chunks, ending with usage."""
        response = await self.complete(request)
        yield StreamChunk(text=response.raw_text)
        yield StreamChunk(
            usage=response.usage, stop_reason=response.stop_reason, refusal=response.refusal
        )


__all__ = [
    "FakeLLMClient",
    "InjectableFailure",
    "InjectedFailureError",
    "LLMScriptError",
]
