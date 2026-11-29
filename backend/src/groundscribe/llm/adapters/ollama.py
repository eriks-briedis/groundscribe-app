"""Ollama, over its native ``/api/chat`` wire format.

On the machine it usually runs on: no key, no account, no bytes leaving it.

**No SDK**, for the reason the OpenAI adapter gives: the request is a dict posted
with ``httpx``, so a test can assert what was actually sent rather than what a
mock was told.

**Nothing comes from the environment, and there is no default address.** The
address is a constructor argument: a machine that happens to be running Ollama
for something else has not thereby volunteered it to this application. Proxy and
certificate variables are not read either.

**The native endpoint, not the OpenAI-compatible one.** Ollama serves
``/v1/chat/completions`` too, and reusing :class:`~groundscribe.llm.adapters.openai.OpenAIClient`
against it would be less code. It would also be wrong: that endpoint silently
ignores ``max_completion_tokens``, which is exactly the key the OpenAI adapter
sends, so every output budget would quietly stop applying — a call that
succeeds, runs long, and leaves a record naming a limit that never existed. The
native endpoint also carries three things the compatibility layer has no
spelling for at all: ``num_ctx``, ``keep_alive`` and ``think``.

**Nothing is defaulted**, the same rule the OpenAI adapter holds to and for the
same reason: an adapter with its own opinion about temperature makes the recorded
``RuntimeConfig`` a lie by omission. The two exceptions are considered ones:
``think`` (see :func:`_thinking`) and ``num_ctx`` (see :data:`DEFAULT_NUM_CTX`).
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from typing import Any, ClassVar, Final

import httpx

from groundscribe.llm.capabilities import ALL_STRUCTURED_OUTPUT_MODES
from groundscribe.llm.endpoint import (
    http_timeout,
    network_failure,
    redirect_target,
    retry_after_seconds,
    safe_detail,
    validate_api_key,
    validate_base_url,
    without_suffix,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMContextOverflow,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMTimeoutError,
    ModelListUnavailable,
)
from groundscribe.llm.protocol import (
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    RuntimeConfig,
    StreamChunk,
    TokenUsage,
    request_timeout,
)

#: Recorded on every invocation as ``client_version``. Bump it when the request
#: this module builds changes shape: a record that cannot name the client build
#: cannot explain why two otherwise identical calls differed.
CLIENT_VERSION: Final = "ollama-native-chat/2"

#: How long the server keeps the model in memory after a call.
#:
#: One operation makes several calls to one model in a row, and on a machine
#: where the model does not fit entirely in VRAM, reloading it between them costs
#: more wall-clock than the generation does. That is a fact about how this
#: application drives the provider, which is why it belongs to the client.
DEFAULT_KEEP_ALIVE: Final = "15m"

#: The context window, in tokens, that a call asks for when its target names none.
#:
#: Ollama allocates the window per call, and a call that names none gets the
#: server's own default, a few thousand tokens, and silently drops the part of
#: the prompt that does not fit. A check sends several passages and an article,
#: so that default is too small for GroundScribe's prompts; 16384 holds them and
#: still fits in the memory of an ordinary machine. A prompt that fills even this
#: is refused (see :func:`_refuse_overflow`) rather than answered from a part.
DEFAULT_NUM_CTX: Final = 16384

CHAT_PATH: Final = "/api/chat"
TAGS_PATH: Final = "/api/tags"

#: Listing models is a lookup, not a generation; it gets a lookup's patience.
LIST_TIMEOUT_SECONDS: Final = 30.0

#: What a server without a model listing answers when asked for one.
_NO_SUCH_LISTING: Final = frozenset({404, 405, 501})

#: The 4xx statuses that describe a moment rather than the request. Every other
#: 4xx says the request itself is unacceptable and is never re-sent.
_WORTH_RETRYING: Final = frozenset({408, 409, 425})

#: What reading a body that is not shaped like an answer raises: a list where an
#: object was expected, a word where a number was, a number too large to hold.
_MALFORMED: Final = (AttributeError, TypeError, ValueError, LookupError, ArithmeticError)


class OllamaClient:
    """Talks to one Ollama server, and to nothing else.

    ``base_url`` is the server's root (``http://localhost:11434``); ``/api/chat``
    and ``/api/tags`` are appended. A trailing ``/api`` is accepted and means the
    same address.

    ``api_key`` is for a server that sits behind one, and is sent as a bearer
    token as the Ollama API documents; a local server needs none, and then no
    ``Authorization`` header is sent.
    """

    provider: ClassVar[str] = "ollama"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 600.0,
        retry_policy: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        model_revision: str | None = None,
        keep_alive: str = DEFAULT_KEEP_ALIVE,
    ) -> None:
        self._key = validate_api_key(api_key)
        self._base_url = without_suffix(
            validate_base_url(base_url, full_path_suffixes=(CHAT_PATH,)), "/api"
        )
        self._timeout = timeout_seconds
        self._transport = transport
        self._keep_alive = keep_alive
        self._retry_policy = retry_policy or RetryPolicy()
        self._metadata = ProviderMetadata(
            provider=self.provider,
            model=model,
            model_revision=model_revision,
            api_version="api",
            client_version=CLIENT_VERSION,
        )

    def __repr__(self) -> str:
        """Never the key: a repr ends up in logs and tracebacks."""
        key = "set" if self._key else "none"
        return (
            f"OllamaClient(model={self._metadata.model!r}, "
            f"base_url={self._base_url!r}, api_key=<{key}>)"
        )

    # ------------------------------------------------------------------
    # The protocol
    # ------------------------------------------------------------------

    @property
    def metadata(self) -> ProviderMetadata:
        return self._metadata

    @property
    def retry_policy(self) -> RetryPolicy:
        return self._retry_policy

    async def complete(self, request: LLMRequest) -> LLMResponse:
        """One call. Raises only on *transport* failure, never on a bad answer."""
        payload = self.build_payload(request)
        async with self._client(request_timeout(request, self._timeout)) as http:
            response = await self._send(http, payload)
        return self._answer(response, _context_sent(payload))

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """The same call, incrementally.

        Newline-delimited JSON; the token counts and the reason it stopped
        arrive on the final frame, and are yielded in the final chunk. A stream
        that closes before that frame is cut off and raises, and so does one
        whose prompt did not fit the context window.
        """
        payload = self.build_payload(request) | {"stream": True}
        timeout = request_timeout(request, self._timeout)
        try:
            async with (
                self._client(timeout) as http,
                http.stream("POST", CHAT_PATH, json=payload) as response,
            ):
                if response.status_code >= 300:
                    # An error body is not streamed to anyone; it has to be read
                    # before it can be reported.
                    await response.aread()
                self._raise_for_status(response, model=str(payload.get("model", "")))
                async for line in response.aiter_lines():
                    frame = self._stream_frame(line)
                    if frame is None:
                        continue
                    chunk = self._chunk(frame)
                    if chunk is not None:
                        if chunk.usage is not None:
                            _refuse_overflow(chunk.usage, _context_sent(payload))
                        yield chunk
                    if frame.get("done"):
                        return
        except httpx.HTTPError as exc:
            raise self._transport_failure(exc, timeout) from None
        raise LLMNetworkError(
            "ollama stream ended before it was complete: no final frame arrived, "
            "so the answer may be cut off"
        )

    # ------------------------------------------------------------------
    # Optional capabilities
    # ------------------------------------------------------------------

    @property
    def structured_output_modes(self) -> tuple[StructuredOutputMode, ...]:
        """All three: a schema, ``format: json`` and prompted are distinct requests."""
        return ALL_STRUCTURED_OUTPUT_MODES

    async def list_models(self) -> tuple[str, ...]:
        """The models the server has pulled, from ``GET {base}/api/tags``."""
        timeout = min(self._timeout, LIST_TIMEOUT_SECONDS)
        async with self._client(timeout) as http:
            try:
                response = await http.get(TAGS_PATH)
            except httpx.HTTPError as exc:
                raise self._transport_failure(exc, timeout) from None
        if response.status_code in _NO_SUCH_LISTING:
            raise ModelListUnavailable("this server does not offer a model list")
        self._raise_for_status(response, model="")
        return _model_names(self._json(response))

    # ------------------------------------------------------------------
    # Building the request
    # ------------------------------------------------------------------

    def build_payload(self, request: LLMRequest) -> dict[str, Any]:
        """The request body, with nothing in it the caller did not ask for.

        Public because it is the thing worth inspecting: the tests assert
        against it. What was sent is the only thing a provenance record can
        honestly be checked against.
        """
        runtime = request.runtime
        payload: dict[str, Any] = {
            "model": runtime.model if runtime is not None else self._metadata.model,
            "messages": _messages(request),
            # Explicit: Ollama streams by default, and a caller that asked for one
            # answer must not have to reassemble it from frames.
            "stream": False,
            "keep_alive": self._keep_alive,
            "options": _options(runtime),
        }

        if runtime is not None:
            constraint = _format(runtime.structured_output_mode, request)
            if constraint is not None:
                payload["format"] = constraint
            payload["think"] = _thinking(runtime)

        return payload

    # ------------------------------------------------------------------
    # Reading the answer
    # ------------------------------------------------------------------

    def _answer(self, response: httpx.Response, context_sent: int) -> LLMResponse:
        """One successful status, read as a chat answer or refused as one.

        A 200 is not yet an answer: it can carry an error, or be valid JSON
        that is not a chat reply at all. Either way the call failed, and it has
        to fail as a provider error that gets recorded rather than as whatever
        exception the first missing key raises. An answer to a prompt that
        filled the ``context_sent`` window is not one either.
        """
        body = self._json(response)
        if body.get("error"):
            detail = safe_detail(str(body["error"]), self._key)
            raise LLMProviderError(f"ollama server answered with an error: {detail}")
        try:
            answer = _interpret(body)
        except _MALFORMED:
            raise LLMProviderError(
                "ollama server answered in a form that is not a chat reply"
            ) from None
        _refuse_overflow(answer.usage, context_sent)
        return answer

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        headers = {"content-type": "application/json"}
        if self._key:
            headers["authorization"] = f"Bearer {self._key}"
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=http_timeout(self._timeout if timeout is None else timeout),
            transport=self._transport,
            headers=headers,
            # The prompt goes to the address that was entered, and to no address
            # that address would rather it went to.
            follow_redirects=False,
            # Nor through a proxy, or under a certificate bundle, that some
            # variable in the process environment names.
            trust_env=False,
        )

    async def _send(self, http: httpx.AsyncClient, payload: dict[str, Any]) -> httpx.Response:
        model = str(payload.get("model", ""))
        try:
            response = await http.post(CHAT_PATH, json=payload)
        except httpx.HTTPError as exc:
            timeout = http.timeout.read if http.timeout.read is not None else self._timeout
            raise self._transport_failure(exc, timeout) from None
        self._raise_for_status(response, model=model)
        return response

    def _transport_failure(
        self, exc: httpx.HTTPError, timeout: float
    ) -> LLMTimeoutError | LLMNetworkError:
        """The typed failure for a call that produced no HTTP answer at all."""
        detail = safe_detail(str(exc) or type(exc).__name__, self._key)
        if isinstance(exc, httpx.TimeoutException) and not isinstance(
            exc, httpx.ConnectTimeout | httpx.PoolTimeout
        ):
            return LLMTimeoutError(
                f"ollama timed out after {timeout}s at {self._base_url}: {detail}"
            )
        # The commonest failure on a local provider by a wide margin, so the
        # message names the fix: the server is not running, or it is not where
        # this installation was told to look.
        return LLMNetworkError(
            f"ollama unreachable at {self._base_url} ({detail}) — is the server "
            "running, and is this its address?",
            reason=network_failure(exc),
        )

    def _json(self, response: httpx.Response) -> Mapping[str, Any]:
        """The body of a successful answer, which has to be a JSON object.

        An address that serves a web page answers 200 as well, and that must
        read as a wrong address rather than as an empty reply from a model.
        """
        try:
            body = response.json()
        except (ValueError, RecursionError):
            body = None
        if not isinstance(body, Mapping):
            raise LLMProviderError(
                "ollama server answered with something that is not a JSON object; "
                "the base URL probably does not point at an Ollama server",
                status_code=response.status_code,
            )
        return body

    def _stream_frame(self, line: str) -> dict[str, Any] | None:
        """One frame; an error frame as the failure it is."""
        frame = _stream_frame(line)
        if frame is not None and frame.get("error"):
            detail = safe_detail(str(frame["error"]), self._key)
            raise LLMProviderError(f"ollama failed while streaming: {detail}")
        return frame

    def _chunk(self, frame: Mapping[str, Any]) -> StreamChunk | None:
        """The chunk a frame carries, or the news that it is not a chat reply."""
        try:
            return _chunk(frame)
        except _MALFORMED:
            raise LLMProviderError(
                "ollama server streamed a frame that is not a chat reply"
            ) from None

    def _raise_for_status(self, response: httpx.Response, *, model: str) -> None:
        """Turn a status into the typed failure the repair ladder branches on."""
        status = response.status_code
        target = redirect_target(response)
        if target is not None:
            raise LLMProviderError(
                f"ollama server answered with a redirect to {safe_detail(target, self._key)}; "
                "redirects are not followed, so enter the final address as the base URL",
                status_code=status,
            )
        if status < 400:
            return
        complaint = _error_detail(response)
        detail = safe_detail(complaint, self._key)
        if status in (401, 403):
            raise LLMAuthenticationError(
                f"ollama server rejected the API key ({status}): {detail}", status_code=status
            )
        if status == 429:
            raise LLMRateLimitError(
                f"ollama rate-limited the call: {detail}",
                retry_after=retry_after_seconds(response),
            )
        if status == 404 and _names_a_model(response):
            # The failure a person actually hits on the first call after naming a
            # model, and the one where naming the fix saves the most time.
            raise LLMModelNotFoundError(
                f"ollama has no model {model!r} ({detail}) — pull it first: ollama pull {model}",
                status_code=status,
            )
        if status == 404:
            raise LLMNotFoundError(
                f"nothing answers at {self._base_url}{CHAT_PATH} (404): {detail}. "
                "The base URL is the server's root, for example http://localhost:11434",
                status_code=status,
            )
        if status < 500 and status not in _WORTH_RETRYING:
            raise LLMInvalidRequestError(
                f"ollama refused the request ({status}): {detail}", status_code=status
            )
        raise LLMProviderError(f"ollama returned {status}: {detail}", status_code=status)


# ----------------------------------------------------------------------
# Translation, kept outside the client so each piece is checkable alone
# ----------------------------------------------------------------------


def _interpret(body: Mapping[str, Any]) -> LLMResponse:
    """Translate one answer, keeping everything that explains it.

    The body is returned as *text*, never parsed into ``output``: the raw
    response is what gets stored, and an adapter that parsed it here would lose
    the malformed answer that explains a repair round.

    An empty answer comes back as an empty answer. On a thinking model with a
    budget too tight for the reasoning trace that is exactly what the provider
    returns, and the trace has to be able to show it rather than raise it away.

    Raises one of ``_MALFORMED`` for a body that is not a chat reply; the caller
    turns that into a provider error.
    """
    message = body["message"]
    return LLMResponse(
        text=str(message.get("content") or ""),
        usage=_usage(body),
        # ``done_reason`` is ``"length"`` when generation stopped at
        # ``num_predict``. Without it a body cut off mid-string is
        # indistinguishable from a model that emitted nonsense, and the two have
        # nothing in common: one is a budget, the other is a prompt.
        stop_reason=str(body.get("done_reason") or "") or None,
    )


def _messages(request: LLMRequest) -> list[dict[str, str]]:
    """The conversation, with the rendered prompt last."""
    messages = [
        {"role": str(message.role), "content": message.content} for message in request.messages
    ]
    if request.prompt:
        messages.append({"role": "user", "content": request.prompt})
    return messages


def _options(runtime: RuntimeConfig | None) -> dict[str, Any]:
    """The sampling parameters the request set, and always the context window.

    ``num_predict`` and ``num_ctx`` are the two carrying real risk if they go
    missing, and they fail in opposite directions:

    * ``num_predict`` absent means the budget never applies, and a call that asked
      for 4096 tokens runs until the model decides to stop.
    * ``num_ctx`` absent means Ollama allocates its own small default and
      **silently truncates the prompt** above it. No error, no warning — the model
      answers confidently about material it was never shown, and the record names
      a prompt that was never delivered in full.

    So the one setting this adds is :data:`DEFAULT_NUM_CTX`, for a request that
    names no context window.
    """
    options: dict[str, Any] = {"num_ctx": DEFAULT_NUM_CTX}
    if runtime is None:
        return options
    if runtime.temperature is not None:
        options["temperature"] = runtime.temperature
    if runtime.top_p is not None:
        options["top_p"] = runtime.top_p
    if runtime.seed is not None:
        options["seed"] = runtime.seed
    if runtime.max_output_tokens is not None:
        options["num_predict"] = runtime.max_output_tokens
    if runtime.context_window is not None:
        options["num_ctx"] = runtime.context_window
    if runtime.stop_sequences:
        options["stop"] = list(runtime.stop_sequences)
    return options


def _context_sent(payload: Mapping[str, Any]) -> int:
    """The context window, in tokens, that ``payload`` asked the server for."""
    return int(payload["options"]["num_ctx"])


def _refuse_overflow(usage: TokenUsage, context_sent: int) -> None:
    """Fail a call whose prompt used up the whole context window it was given.

    Ollama cuts a prompt that is longer than the window and still answers, and
    the only trace is the number of prompt tokens it reports: the window itself
    when it had to cut. At or above the window sent, the prompt did not fit.
    """
    if usage.input_tokens >= context_sent:
        raise LLMContextOverflow()


def _format(mode: StructuredOutputMode, request: LLMRequest) -> Any | None:
    """How the schema is enforced, in the provider's own spelling.

    Ollama constrains *decoding* against a real JSON Schema, which is a stronger
    guarantee than the compatibility endpoint's JSON mode, and the reason a local
    model can be held to a schema at all.

    ``NATIVE_SCHEMA`` with no schema to enforce degrades to asking for JSON rather
    than sending a malformed request, and the recorded mode still says what was
    asked for — so the weaker constraint is visible rather than silent.
    """
    if mode is StructuredOutputMode.NATIVE_SCHEMA and request.output_schema:
        return request.output_schema
    if mode in (StructuredOutputMode.NATIVE_SCHEMA, StructuredOutputMode.JSON_MODE):
        return "json"
    return None


def _thinking(runtime: RuntimeConfig) -> Any:
    """Whether the model may reason before answering, and how hard.

    The one setting this adapter sends unconditionally, against the no-defaults
    rule the rest of the module follows.

    On a thinking model the reasoning trace is spent from the same
    ``num_predict`` budget as the answer, and it is spent *first*: with thinking
    on and a small budget, the provider returns nothing but reasoning, an empty
    ``content`` and a ``length`` stop. Inheriting the model's own default would
    therefore make a tightly budgeted call return nothing at all.

    ``reasoning_effort`` unset therefore means thinking off. That is the field's
    plain meaning — no reasoning effort was requested — rather than an opinion
    invented here, and the recorded ``RuntimeConfig`` says the same thing. A call
    that wants reasoning names an effort and gets it.
    """
    effort = (runtime.reasoning_effort or "").strip().lower()
    if not effort or effort in {"none", "off", "false"}:
        return False
    if effort in {"true", "on"}:
        return True
    # A level ("low"/"medium"/"high"), passed through as the provider spells it. An
    # effort this model does not support is rejected loudly, which is what a
    # configuration mistake deserves to be.
    return effort


def _usage(body: Mapping[str, Any]) -> TokenUsage:
    """Tokens as reported, under Ollama's own names.

    ``eval_count`` includes any reasoning tokens, which is the honest figure: they
    were generated, they were paid for in time and memory, and a count that hid
    them would make an exhausted budget inexplicable.
    """
    return TokenUsage(
        input_tokens=int(body.get("prompt_eval_count") or 0),
        output_tokens=int(body.get("eval_count") or 0),
    )


def _error_detail(response: httpx.Response) -> str:
    """The provider's own message, which is the useful half of a failure.

    Unbounded and unscrubbed: this is what the classification reads. Anything
    that leaves in an exception goes through ``safe_detail`` first.
    """
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return response.text
    if isinstance(body, Mapping):
        return str(body.get("error") or body)
    return str(body)


def _names_a_model(response: httpx.Response) -> bool:
    """Whether a 404 came from Ollama itself, about a model it does not have.

    Ollama answers an unknown model with a JSON object carrying ``error``. A 404
    in any other form was produced by whatever else is listening at that
    address, which means the address is wrong rather than the model.
    """
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return False
    return isinstance(body, Mapping) and bool(body.get("error"))


def _model_names(body: Mapping[str, Any]) -> tuple[str, ...]:
    """The names out of a tag listing, or the news that this is not one."""
    entries = body.get("models")
    if not isinstance(entries, list):
        raise ModelListUnavailable("this server's model list is not in the expected form")
    return tuple(
        str(entry.get("name") or entry.get("model"))
        for entry in entries
        if isinstance(entry, Mapping) and (entry.get("name") or entry.get("model"))
    )


def _stream_frame(line: str) -> dict[str, Any] | None:
    """One newline-delimited JSON frame.

    Ollama streams NDJSON rather than server-sent events, so there is no ``data:``
    prefix and no ``[DONE]`` sentinel — the final frame is the one carrying the
    token counts.
    """
    if not line.strip():
        return None
    try:
        frame = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return frame if isinstance(frame, dict) else None


def _chunk(frame: Mapping[str, Any]) -> StreamChunk | None:
    """The text one frame carries, and on the final frame the usage and stop reason."""
    text = str((frame.get("message") or {}).get("content") or "")
    if not frame.get("done"):
        return StreamChunk(text=text) if text else None
    return StreamChunk(
        text=text,
        usage=_usage(frame),
        stop_reason=str(frame.get("done_reason") or "") or None,
    )


__all__ = [
    "CHAT_PATH",
    "CLIENT_VERSION",
    "DEFAULT_KEEP_ALIVE",
    "DEFAULT_NUM_CTX",
    "TAGS_PATH",
    "OllamaClient",
]
