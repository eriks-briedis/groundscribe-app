"""Anthropic's Messages API, written from its public documentation.

**No SDK**, for the reason the other adapters give: the request is a dict posted
with ``httpx``, so a test can assert what was actually sent, and nothing the
caller did not choose can ride along. It also means nothing here can pick up a
credential from the process: a key reaches this module as a constructor argument
or not at all.

**Nothing comes from the environment, and there is no default address.** The
address, the key and the model are constructor arguments; proxy and certificate
variables are not read either. The key, when there is one, is sent as
``x-api-key``; a gateway that needs none gets no key header.

**One thing is defaulted, because the API requires it.** ``max_tokens`` is
mandatory on every Messages request. A request that names a budget sends that
budget; one that does not sends :data:`DEFAULT_MAX_TOKENS`, and
:meth:`AnthropicClient.build_payload` shows which. Every other setting is sent
only if the request set it. ``seed`` has no equivalent in this API and is not
sent.

**Structured output.** ``NATIVE_SCHEMA`` uses the API's JSON-schema output
format (``output_config.format``). There is no separate JSON mode in this
dialect: under ``JSON_MODE`` and ``PROMPTED`` no constraint is sent, and the
instructions in the prompt are the only one there is. That is why
:attr:`AnthropicClient.structured_output_modes` names two modes, not three.

**Failures are typed before they leave**, and the key is scrubbed from anything
raised.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from typing import Any, ClassVar, Final

import httpx

# The schema subset strict structured output accepts is the same on both
# dialects (every object closed, content constraints left to validation), so the
# rewrite is shared rather than written twice and allowed to drift.
from groundscribe.llm.adapters.openai import strict_schema
from groundscribe.llm.endpoint import (
    http_timeout,
    redirect_target,
    retry_after_seconds,
    safe_detail,
    transport_failure,
    validate_api_key,
    validate_base_url,
    without_suffix,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    ModelListUnavailable,
)
from groundscribe.llm.protocol import (
    LENGTH_STOP,
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    RuntimeConfig,
    StreamChunk,
    TokenUsage,
    request_timeout,
)

#: The ``anthropic-version`` header sent with every request.
API_VERSION: Final = "2023-06-01"

#: Recorded on every invocation as ``client_version``. Bump it when the request
#: this module builds changes shape.
CLIENT_VERSION: Final = "anthropic-messages/1"

MESSAGES_PATH: Final = "/v1/messages"
MODELS_PATH: Final = "/v1/models"

#: What ``max_tokens`` is when the request names no budget.
#:
#: The API refuses a request without one, so there has to be a number. A model
#: that thinks before it answers spends the same budget on its thinking, so a
#: small one ends long answers early. A request that names a budget always sends
#: that instead.
DEFAULT_MAX_TOKENS: Final = 16384

#: Listing models is a lookup, not a generation; it gets a lookup's patience.
LIST_TIMEOUT_SECONDS: Final = 30.0

#: The largest page the Models API serves.
_MODELS_PAGE_SIZE: Final = 1000

#: What an endpoint without a model listing answers when asked for one.
_NO_SUCH_LISTING: Final = frozenset({404, 405, 501})

#: Stop reasons that mean "the output budget ran out", in this API's words.
_LENGTH_STOPS: Final = frozenset({"max_tokens", "model_context_window_exceeded"})

#: The 4xx statuses that describe a moment rather than the request. Every other
#: 4xx says the request itself is unacceptable and is never re-sent.
_WORTH_RETRYING: Final = frozenset({408, 409, 425})

#: What reading a body that is not shaped like an answer raises: a list where an
#: object was expected, a word where a number was, a number too large to hold.
_MALFORMED: Final = (AttributeError, TypeError, ValueError, LookupError, ArithmeticError)


class AnthropicClient:
    """Talks to one Messages API endpoint, and to nothing else.

    ``base_url`` is the endpoint's root (``https://api.example.com``);
    ``/v1/messages`` and ``/v1/models`` are appended. A trailing ``/v1`` is
    accepted and means the same address.
    """

    provider: ClassVar[str] = "anthropic"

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
        default_max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> None:
        self._key = validate_api_key(api_key)
        self._base_url = without_suffix(
            validate_base_url(base_url, full_path_suffixes=("/messages",)), "/v1"
        )
        self._timeout = timeout_seconds
        self._transport = transport
        self._default_max_tokens = default_max_tokens
        self._retry_policy = retry_policy or RetryPolicy()
        self._metadata = ProviderMetadata(
            provider=self.provider,
            model=model,
            model_revision=model_revision,
            api_version=API_VERSION,
            client_version=CLIENT_VERSION,
        )

    def __repr__(self) -> str:
        """Never the key: a repr ends up in logs and tracebacks."""
        key = "set" if self._key else "none"
        return (
            f"AnthropicClient(model={self._metadata.model!r}, "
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
            try:
                response = await http.post(MESSAGES_PATH, json=payload)
            except httpx.HTTPError as exc:
                raise transport_failure(exc, label="anthropic", key=self._key) from None
        self._raise_for_status(response)
        return self._answer(response)

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """The same call, as server-sent events.

        Text arrives as it is generated. The token counts are split across the
        stream — the prompt's at the start, the answer's at the end — and are
        yielded once, with the stop reason, in the final chunk when the stream
        ends. A stream that closes before ``message_stop`` is cut off, however
        much text it delivered, and raises.
        """
        payload = self.build_payload(request) | {"stream": True}
        opening: Mapping[str, Any] = {}
        closing: StreamChunk | None = None
        complete = False
        try:
            async with (
                self._client(request_timeout(request, self._timeout)) as http,
                http.stream("POST", MESSAGES_PATH, json=payload) as response,
            ):
                if response.status_code >= 300:
                    # An error body is not streamed to anyone; it has to be read
                    # before it can be reported.
                    await response.aread()
                self._raise_for_status(response)
                async for line in response.aiter_lines():
                    event = _stream_event(line)
                    if event is None:
                        continue
                    kind = event.get("type")
                    if kind == "error":
                        raise self._stream_failure(event.get("error"))
                    if kind == "message_start":
                        opening = _mapping(_mapping(event.get("message")).get("usage"))
                    elif kind == "content_block_delta":
                        text = _delta_text(event)
                        if text:
                            yield StreamChunk(text=text)
                    elif kind == "message_delta":
                        closing = self._closing_chunk(opening, event)
                    elif kind == "message_stop":
                        complete = True
                        if closing is not None:
                            yield closing
        except httpx.HTTPError as exc:
            raise transport_failure(exc, label="anthropic", key=self._key) from None
        if not complete:
            raise LLMNetworkError(
                "anthropic stream ended before it was complete: no message_stop arrived, "
                "so the answer may be cut off"
            )

    # ------------------------------------------------------------------
    # Optional capabilities
    # ------------------------------------------------------------------

    @property
    def structured_output_modes(self) -> tuple[StructuredOutputMode, ...]:
        """A JSON schema, or prompted. This dialect has no JSON mode between them."""
        return (StructuredOutputMode.NATIVE_SCHEMA, StructuredOutputMode.PROMPTED)

    async def list_models(self) -> tuple[str, ...]:
        """The model ids the endpoint lists under ``GET {base}/v1/models``."""
        async with self._client(min(self._timeout, LIST_TIMEOUT_SECONDS)) as http:
            try:
                response = await http.get(MODELS_PATH, params={"limit": _MODELS_PAGE_SIZE})
            except httpx.HTTPError as exc:
                raise transport_failure(exc, label="anthropic", key=self._key) from None
        if response.status_code in _NO_SUCH_LISTING:
            raise ModelListUnavailable("this endpoint does not offer a model list")
        self._raise_for_status(response)
        return _model_ids(self._json(response))

    # ------------------------------------------------------------------
    # Building the request
    # ------------------------------------------------------------------

    def build_payload(self, request: LLMRequest) -> dict[str, Any]:
        """The request body: what the caller asked for, plus the required budget.

        Public because it is the thing worth inspecting: the tests assert
        against it, and it is where the one default this adapter supplies can be
        seen.
        """
        runtime = request.runtime
        system, messages = _conversation(request)
        payload: dict[str, Any] = {
            "model": runtime.model if runtime is not None else self._metadata.model,
            "max_tokens": self._default_max_tokens,
            "messages": messages,
        }
        if system:
            payload["system"] = system

        if runtime is not None:
            payload.update(_sampling(runtime))
            output_config = _output_config(runtime, request)
            if output_config:
                payload["output_config"] = output_config
        return payload

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------

    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=http_timeout(self._timeout if timeout is None else timeout),
            transport=self._transport,
            headers=self._headers(),
            # The prompt and the key go to the address that was entered, and to
            # no address that address would rather they went to.
            follow_redirects=False,
            # Nor through a proxy, or under a certificate bundle, that some
            # variable in the process environment names.
            trust_env=False,
        )

    def _headers(self) -> dict[str, str]:
        """What every request carries. No key, no ``x-api-key`` header."""
        headers = {"content-type": "application/json", "anthropic-version": API_VERSION}
        if self._key:
            headers["x-api-key"] = self._key
        return headers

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
                "anthropic endpoint answered with something that is not a JSON object; "
                "the base URL probably does not point at a Messages API",
                status_code=response.status_code,
            )
        return body

    def _answer(self, response: httpx.Response) -> LLMResponse:
        """One successful status, read as a message or refused as one.

        A 200 is not yet an answer: a gateway can put an error in it, and a
        body can be valid JSON and still not be a message. Either way the call
        failed, and it has to fail as a provider error that gets recorded rather
        than as whatever exception the first missing key raises.
        """
        body = self._json(response)
        if body.get("type") == "error" or (body.get("error") and "content" not in body):
            raise self._stream_failure(body.get("error"))
        try:
            return _interpret(body)
        except _MALFORMED:
            raise LLMProviderError(
                "anthropic endpoint answered in a form that is not a message"
            ) from None

    def _closing_chunk(self, opening: Mapping[str, Any], event: Mapping[str, Any]) -> StreamChunk:
        """What the stream's last ``message_delta`` says: the counts and why it stopped."""
        delta = _mapping(event.get("delta"))
        stop_reason = str(delta.get("stop_reason") or "") or None
        try:
            usage = _usage({**opening, **_mapping(event.get("usage"))})
        except _MALFORMED:
            raise LLMProviderError(
                "anthropic endpoint streamed token counts that are not numbers"
            ) from None
        return StreamChunk(
            usage=usage,
            stop_reason=_stop_reason(stop_reason),
            refusal=_refusal(delta) if stop_reason == "refusal" else None,
        )

    def _raise_for_status(self, response: httpx.Response) -> None:
        """Turn a status into the typed failure the repair ladder branches on."""
        status = response.status_code
        target = redirect_target(response)
        if target is not None:
            raise LLMProviderError(
                f"anthropic endpoint answered with a redirect to "
                f"{safe_detail(target, self._key)}; redirects are not followed, "
                "so enter the final address as the base URL",
                status_code=status,
            )
        if status < 400:
            return
        kind, complaint = _error(response)
        raise self._failure(
            status, kind, complaint, retry_after=retry_after_seconds(response)
        ) from None

    def _stream_failure(self, error: Any) -> LLMError:
        """An error that arrived under a 200, typed as the same error by status.

        Inside an open stream, or in a body a gateway answered 200 with, the
        HTTP status says nothing, so the error's own type is all there is to
        classify by.
        """
        details = _mapping(error)
        kind = str(details.get("type") or "")
        complaint = str(details.get("message") or error or "the stream reported an error")
        return self._failure(_STATUS_OF.get(kind, 500), kind, complaint, retry_after=None)

    def _failure(
        self, status: int, kind: str, complaint: str, *, retry_after: float | None
    ) -> LLMError:
        """The typed failure for one error answer.

        Classified by status first and by the error's own ``type`` second: a
        gateway in front of the API may keep one and not the other.
        """
        detail = safe_detail(complaint, self._key)
        if status in (401, 403) or kind in ("authentication_error", "permission_error"):
            return LLMAuthenticationError(
                f"anthropic endpoint rejected the API key ({status}): {detail}", status_code=status
            )
        if status == 404 or kind == "not_found_error":
            if "model" in complaint.lower():
                return LLMModelNotFoundError(
                    f"anthropic endpoint does not know this model ({status}): {detail}",
                    status_code=status,
                )
            return LLMNotFoundError(
                f"anthropic endpoint has nothing at this address ({status}): {detail}. "
                "The base URL is the endpoint's root, without /v1/messages",
                status_code=status,
            )
        if status == 429 or kind == "rate_limit_error":
            return LLMRateLimitError(
                f"anthropic rate-limited the call: {detail}", retry_after=retry_after
            )
        if status == 400 and schema_rejected(complaint):
            return LLMSchemaRejected(f"anthropic refused the schema: {detail}", status_code=status)
        if status == 529 or kind == "overloaded_error":
            return LLMProviderError(f"anthropic is overloaded: {detail}", status_code=status)
        if status < 500 and status not in _WORTH_RETRYING:
            return LLMInvalidRequestError(
                f"anthropic refused the request ({status}): {detail}", status_code=status
            )
        return LLMProviderError(f"anthropic returned {status}: {detail}", status_code=status)


# ----------------------------------------------------------------------
# Translation, kept outside the client so each piece is checkable alone
# ----------------------------------------------------------------------

#: The status each documented error type is served with. Used for an error that
#: arrives inside an open stream, where the HTTP status is already 200.
_STATUS_OF: Final[Mapping[str, int]] = {
    "invalid_request_error": 400,
    "authentication_error": 401,
    "permission_error": 403,
    "not_found_error": 404,
    "rate_limit_error": 429,
    "api_error": 500,
    "overloaded_error": 529,
}


def _conversation(request: LLMRequest) -> tuple[str, list[dict[str, str]]]:
    """The system text and the turns, which this API takes separately.

    System messages are lifted out and joined: the Messages API has one
    ``system`` field rather than a system role among the turns. The rendered
    prompt goes last, as in every adapter.
    """
    system: list[str] = []
    messages: list[dict[str, str]] = []
    for message in request.messages:
        if str(message.role) == "system":
            system.append(message.content)
        else:
            messages.append({"role": str(message.role), "content": message.content})
    if request.prompt:
        messages.append({"role": "user", "content": request.prompt})
    return "\n\n".join(system), messages


def _sampling(runtime: RuntimeConfig) -> dict[str, Any]:
    """Only the parameters the request actually set.

    Absent, never defaulted. Newer models refuse sampling parameters outright,
    so a request that names none must send none; one that does name them gets
    the endpoint's own answer rather than a silent omission.
    """
    settings: dict[str, Any] = {}
    if runtime.max_output_tokens is not None:
        settings["max_tokens"] = runtime.max_output_tokens
    if runtime.temperature is not None:
        settings["temperature"] = runtime.temperature
    if runtime.top_p is not None:
        settings["top_p"] = runtime.top_p
    if runtime.stop_sequences:
        settings["stop_sequences"] = list(runtime.stop_sequences)
    return settings


def _output_config(runtime: RuntimeConfig, request: LLMRequest) -> dict[str, Any]:
    """The output settings: the schema to enforce and the effort, when asked for.

    Only ``NATIVE_SCHEMA`` with a schema sends a format. Every other mode sends
    none, because this API has no weaker constraint to fall back to; the
    recorded mode still says what was asked for.
    """
    config: dict[str, Any] = {}
    if runtime.structured_output_mode is StructuredOutputMode.NATIVE_SCHEMA and (
        request.output_schema
    ):
        config["format"] = {
            "type": "json_schema",
            "schema": strict_schema(request.output_schema),
        }
    if runtime.reasoning_effort:
        config["effort"] = runtime.reasoning_effort
    return config


#: What a 400 says when the schema, rather than the request, was refused.
_SCHEMA_REJECTED: Final = ("output_config", "output_format", "json_schema", "schema")


def schema_rejected(complaint: str) -> bool:
    """Whether a 400 means the schema was refused rather than the request.

    Read off the message because the status cannot tell them apart. Any 400 that
    talks about the schema or the field carrying it counts: the fix is the same
    whether the endpoint disliked this schema or does not know the feature.
    """
    lowered = complaint.lower()
    return any(marker in lowered for marker in _SCHEMA_REJECTED)


def _interpret(body: Mapping[str, Any]) -> LLMResponse:
    """Translate one answer, keeping everything that explains it.

    The text blocks are joined and returned as *text*, never parsed. Reasoning
    blocks are not part of the answer and are left out of it.
    """
    blocks = [block for block in body["content"] if isinstance(block, Mapping)]
    stop_reason = str(body.get("stop_reason") or "") or None
    return LLMResponse(
        text="".join(str(block.get("text") or "") for block in blocks if _is(block, "text")),
        refusal=_refusal(body) if stop_reason == "refusal" else None,
        usage=_usage(_mapping(body.get("usage"))),
        stop_reason=_stop_reason(stop_reason),
    )


def _stop_reason(reason: str | None) -> str | None:
    """``max_tokens`` is this API's word for what the protocol calls a length stop.

    It is the one reason translated, because the generator acts on it; every
    other reason is kept as the provider gave it.
    """
    return LENGTH_STOP if reason in _LENGTH_STOPS else reason


def _is(block: Mapping[str, Any], kind: str) -> bool:
    return block.get("type") == kind


def _mapping(value: Any) -> Mapping[str, Any]:
    """``value`` if it is an object, else an empty one."""
    return value if isinstance(value, Mapping) else {}


def _refusal(body: Mapping[str, Any]) -> str:
    """Why the model declined, in the API's words when it gave any."""
    details = _mapping(body.get("stop_details"))
    explanation = str(details.get("explanation") or "").strip()
    if explanation:
        return explanation
    category = str(details.get("category") or "").strip()
    if category:
        return f"the model declined to answer (category: {category})"
    return "the model declined to answer"


def _usage(raw: Mapping[str, Any]) -> TokenUsage:
    """Tokens as reported, with the prompt total put back together.

    This API reports the uncached remainder as ``input_tokens`` and the cached
    parts beside it, where :class:`TokenUsage` holds the whole prompt in
    ``input_tokens`` and the cached part as a component of it. Summed here, so
    the figure means the same thing whichever client recorded it.
    """
    read = raw.get("cache_read_input_tokens")
    written = raw.get("cache_creation_input_tokens")
    return TokenUsage(
        input_tokens=int(raw.get("input_tokens") or 0) + int(read or 0) + int(written or 0),
        output_tokens=int(raw.get("output_tokens") or 0),
        # ``None`` when not reported: "no figure" and "no cache hit" differ.
        cached_input_tokens=int(read) if read is not None else None,
    )


def _error(response: httpx.Response) -> tuple[str, str]:
    """An error answer's type and message. Unbounded and unscrubbed."""
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return "", response.text
    error = body.get("error") if isinstance(body, Mapping) else None
    if isinstance(error, Mapping):
        return str(error.get("type") or ""), str(error.get("message") or error)
    return "", str(error or body)


def _model_ids(body: Mapping[str, Any]) -> tuple[str, ...]:
    """The ids out of a model listing, or the news that this is not one."""
    entries = body.get("data")
    if not isinstance(entries, list):
        raise ModelListUnavailable("this endpoint's model list is not in the expected form")
    return tuple(
        str(entry["id"]) for entry in entries if isinstance(entry, Mapping) and entry.get("id")
    )


def _stream_event(line: str) -> dict[str, Any] | None:
    """The JSON of one ``data:`` line, or nothing when the line carries none.

    The ``event:`` lines are not read: every data object names its own type.
    """
    if not line.startswith("data:"):
        return None
    try:
        event = json.loads(line[len("data:") :].strip())
    except (ValueError, RecursionError):
        return None
    return event if isinstance(event, dict) else None


def _delta_text(event: Mapping[str, Any]) -> str:
    """The visible text one delta adds; anything else adds none."""
    delta = _mapping(event.get("delta"))
    return str(delta.get("text") or "") if delta.get("type") == "text_delta" else ""


__all__ = [
    "API_VERSION",
    "CLIENT_VERSION",
    "DEFAULT_MAX_TOKENS",
    "MESSAGES_PATH",
    "MODELS_PATH",
    "AnthropicClient",
    "schema_rejected",
]
