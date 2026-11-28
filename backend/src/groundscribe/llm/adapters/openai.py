"""OpenAI-compatible endpoints, over the Chat Completions wire format.

**No SDK.** The request is assembled as a dict and posted with ``httpx``. What
this needs is a dozen keys of JSON, and what it must *not* do — send a setting
nobody chose, hide what was transmitted, drift from the recorded request — is
far easier to hold to in code that reads in one screen than through a client
library's option matrix. It also makes the adapter testable against a transport,
so a test can assert what was actually sent rather than what a mock was told.

**Nothing comes from the environment, and there is no default address.** The
address, the key and the model are constructor arguments and nothing else: they
belong to a stored connection its owner configured, and a process-wide variable
or a built-in provider that could stand in for one would send somebody's
material to an endpoint they never chose. Proxy and certificate variables are
not read either.

**The key is optional.** A local or self-hosted endpoint often has none, and
then no ``Authorization`` header is sent at all — an empty bearer token is a
credential some servers reject and others log.

**Nothing is defaulted here.** Every sampling parameter is sent only if the
request set it. An adapter that supplied its own temperature would make the
recorded ``RuntimeConfig`` a lie by omission. It matters practically too:
reasoning models reject ``temperature`` and ``top_p`` outright, so a request
that names neither must send neither.

**Failures are typed before they leave.** The repair ladder branches on *why* a
call failed, so an HTTP status becomes the error the ladder acts on — and the
API key is scrubbed from anything raised, because an error message is the one
place in a system a secret leaks by accident.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Mapping
from typing import Any, ClassVar, Final, Literal

import httpx

from groundscribe.llm.capabilities import ALL_STRUCTURED_OUTPUT_MODES
from groundscribe.llm.endpoint import (
    http_timeout,
    redirect_target,
    retry_after_seconds,
    safe_detail,
    transport_failure,
    validate_api_key,
    validate_base_url,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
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
CLIENT_VERSION: Final = "openai-chat-completions/1"

#: Appended to the base URL. The base carries the version segment.
CHAT_PATH: Final = "/chat/completions"
MODELS_PATH: Final = "/models"

#: Listing models is a lookup, not a generation; it gets a lookup's patience.
LIST_TIMEOUT_SECONDS: Final = 30.0

#: The two names an output budget goes by. The newer one is the default because
#: reasoning models reject the older; the older exists because some compatible
#: servers know no other.
OutputBudgetParameter = Literal["max_completion_tokens", "max_tokens"]

#: What an endpoint without a model listing answers when asked for one.
_NO_SUCH_LISTING: Final = frozenset({404, 405, 501})

#: The 4xx statuses that describe a moment rather than the request: a timeout
#: upstream, a conflict, a server not ready. Every other 4xx says the request
#: itself is unacceptable and is never re-sent.
_WORTH_RETRYING: Final = frozenset({408, 409, 425})

#: What reading a body that is not shaped like an answer raises: a list where an
#: object was expected, a word where a number was, a number too large to hold.
_MALFORMED: Final = (AttributeError, TypeError, ValueError, LookupError, ArithmeticError)

#: What a refusal reads as when the endpoint's filter, not the model, made it.
CONTENT_FILTER_STOP: Final = "content_filter"

#: The data that ends a Chat Completions stream.
_DONE: Final = "[DONE]"


class OpenAIClient:
    """Talks to one Chat Completions endpoint, and to nothing else.

    ``base_url`` is the address *including* its version segment, as the provider
    documents it (``https://api.example.com/v1``); ``/chat/completions`` and
    ``/models`` are appended to it. Nothing is guessed: a base URL without the
    version segment is called as entered and answers 404.
    """

    provider: ClassVar[str] = "openai"

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None = None,
        organization: str | None = None,
        timeout_seconds: float = 600.0,
        retry_policy: RetryPolicy | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        model_revision: str | None = None,
        output_budget_parameter: OutputBudgetParameter = "max_completion_tokens",
    ) -> None:
        self._key = validate_api_key(api_key)
        self._base_url = validate_base_url(base_url, full_path_suffixes=(CHAT_PATH,))
        self._organization = organization
        self._timeout = timeout_seconds
        self._transport = transport
        self._retry_policy = retry_policy or RetryPolicy()
        self._budget_parameter: OutputBudgetParameter = output_budget_parameter
        self._stream_usage = True
        self._notes: list[str] = []
        self._metadata = ProviderMetadata(
            provider=self.provider,
            model=model,
            model_revision=model_revision,
            api_version="v1",
            client_version=CLIENT_VERSION,
        )

    def __repr__(self) -> str:
        """Never the key: a repr ends up in logs and tracebacks."""
        key = "set" if self._key else "none"
        return (
            f"OpenAIClient(model={self._metadata.model!r}, "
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
            while True:
                try:
                    response = await http.post(CHAT_PATH, json=payload)
                except httpx.HTTPError as exc:
                    raise transport_failure(exc, label="openai", key=self._key) from None
                adapted = self._adapted(response, payload)
                if adapted is None:
                    break
                payload = adapted
        self._raise_for_status(response)
        return self._answer(response)

    async def stream(self, request: LLMRequest) -> AsyncIterator[StreamChunk]:
        """The same call, incrementally.

        Usage is requested with the stream and arrives on its final frame, unless
        the endpoint turned out not to accept the request for it. It is yielded
        with the finish reason in the final chunk, when ``[DONE]`` arrives. Some
        servers close the stream after the frame that carries the finish reason
        and send no ``[DONE]``; that is a complete stream too. One that ends
        with neither was cut off and raises.
        """
        payload = self.build_payload(request) | {"stream": True}
        if self._stream_usage:
            payload["stream_options"] = {"include_usage": True}
        async with self._client(request_timeout(request, self._timeout)) as http:
            while True:
                try:
                    async with http.stream("POST", CHAT_PATH, json=payload) as response:
                        if response.status_code >= 300:
                            # An error body is not streamed to anyone; it has to
                            # be read before it can be reported.
                            await response.aread()
                        adapted = self._adapted(response, payload)
                        if adapted is None:
                            self._raise_for_status(response)
                            ending = _StreamEnding()
                            async for line in response.aiter_lines():
                                if _is_done(line):
                                    yield ending.chunk()
                                    return
                                chunk = self._stream_chunk(line, ending)
                                if chunk is not None:
                                    yield chunk
                            if ending.finished:
                                yield ending.chunk()
                                return
                            raise LLMNetworkError(
                                "openai stream ended before it was complete: neither [DONE] "
                                "nor a finish reason arrived, so the answer may be cut off"
                            )
                        payload = adapted
                except httpx.HTTPError as exc:
                    raise transport_failure(exc, label="openai", key=self._key) from None

    # ------------------------------------------------------------------
    # Optional capabilities
    # ------------------------------------------------------------------

    @property
    def structured_output_modes(self) -> tuple[StructuredOutputMode, ...]:
        """All three: a JSON schema, JSON mode and prompted are distinct requests."""
        return ALL_STRUCTURED_OUTPUT_MODES

    @property
    def compatibility_notes(self) -> tuple[str, ...]:
        """How this instance had to adapt to its endpoint, one sentence each."""
        return tuple(self._notes)

    @property
    def output_budget_parameter(self) -> OutputBudgetParameter:
        """The name the output budget is sent under, after any adaptation."""
        return self._budget_parameter

    async def list_models(self) -> tuple[str, ...]:
        """The model ids the endpoint lists under ``GET {base}/models``."""
        async with self._client(min(self._timeout, LIST_TIMEOUT_SECONDS)) as http:
            try:
                response = await http.get(MODELS_PATH)
            except httpx.HTTPError as exc:
                raise transport_failure(exc, label="openai", key=self._key) from None
        if response.status_code in _NO_SUCH_LISTING:
            raise ModelListUnavailable("this endpoint does not offer a model list")
        self._raise_for_status(response)
        return _model_ids(self._json(response))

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
        }

        if runtime is not None:
            payload.update(_sampling(runtime, self._budget_parameter))
            response_format = _response_format(runtime.structured_output_mode, request)
            if response_format is not None:
                payload["response_format"] = response_format
            if runtime.reasoning_effort:
                payload["reasoning_effort"] = runtime.reasoning_effort
        return payload

    def _adapted(self, response: httpx.Response, payload: dict[str, Any]) -> dict[str, Any] | None:
        """The payload to send instead, when the endpoint refused an optional key.

        Compatible servers differ in two places this adapter can do without, and
        each says so with a 400 that names the key it did not accept:

        * ``max_completion_tokens`` — older servers only know ``max_tokens``. The
          budget is re-sent under that name, so it still applies.
        * ``stream_options`` — the request for token usage on a stream. Dropped;
          the stream then simply carries no usage.

        Either adaptation is remembered for the life of this instance and added
        to :attr:`compatibility_notes`, so it is reported rather than silent.
        ``None`` means the answer is final and is to be read as it stands. Each
        adaptation removes the key that triggered it, so there can be at most
        two re-sends for one call.
        """
        if response.status_code not in (400, 422):
            return None
        complaint = _error_detail(response).lower()
        if "max_completion_tokens" in payload and "max_completion_tokens" in complaint:
            self._budget_parameter = "max_tokens"
            self._notes.append(
                "This endpoint does not accept max_completion_tokens, so the output "
                "budget is sent under the older name max_tokens."
            )
            adapted = dict(payload)
            adapted["max_tokens"] = adapted.pop("max_completion_tokens")
            return adapted
        if "stream_options" in payload and "stream_options" in complaint:
            self._stream_usage = False
            self._notes.append(
                "This endpoint does not accept stream_options, so streamed replies "
                "carry no token counts."
            )
            return {name: value for name, value in payload.items() if name != "stream_options"}
        return None

    # ------------------------------------------------------------------
    # Reading the answer
    # ------------------------------------------------------------------

    def _answer(self, response: httpx.Response) -> LLMResponse:
        """One successful status, read as a chat completion or refused as one.

        A 200 is not yet an answer. Gateways put errors in 200 bodies, and a
        body can be valid JSON and still not be a completion; either way the
        call failed, and it has to fail as a provider error that gets recorded
        rather than as whatever exception the first missing key raises.
        """
        body = self._json(response)
        if body.get("error") and not body.get("choices"):
            detail = safe_detail(_error_text(body["error"]), self._key)
            raise LLMProviderError(f"openai endpoint answered with an error: {detail}")
        try:
            return _interpret(body)
        except _MALFORMED:
            raise LLMProviderError(
                "openai endpoint answered in a form that is not a chat completion"
            ) from None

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
                "openai endpoint answered with something that is not a JSON object; "
                "the base URL probably does not point at a Chat Completions API",
                status_code=response.status_code,
            )
        return body

    def _stream_chunk(self, line: str, ending: _StreamEnding) -> StreamChunk | None:
        """One server-sent frame as a chunk; an error frame as the failure it is."""
        frame = _stream_frame(line)
        if frame is None:
            return None
        if frame.get("error"):
            detail = safe_detail(_error_text(frame["error"]), self._key)
            raise LLMProviderError(f"openai failed while streaming: {detail}")
        try:
            return ending.take(frame)
        except _MALFORMED:
            raise LLMProviderError(
                "openai endpoint streamed a frame that is not a chat completion chunk"
            ) from None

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
        """What every request carries. No key, no ``Authorization`` header."""
        headers = {"content-type": "application/json"}
        if self._key:
            headers["authorization"] = f"Bearer {self._key}"
        if self._organization:
            headers["openai-organization"] = self._organization
        return headers

    def _raise_for_status(self, response: httpx.Response) -> None:
        """Turn a status into the typed failure the repair ladder branches on."""
        status = response.status_code
        target = redirect_target(response)
        if target is not None:
            raise LLMProviderError(
                f"openai endpoint answered with a redirect to {safe_detail(target, self._key)}; "
                "redirects are not followed, so enter the final address as the base URL",
                status_code=status,
            )
        if status < 400:
            return
        complaint = _error_detail(response)
        detail = safe_detail(complaint, self._key)
        if status in (401, 403):
            raise LLMAuthenticationError(
                f"openai endpoint rejected the API key ({status}): {detail}", status_code=status
            )
        if _model_missing(status, complaint):
            raise LLMModelNotFoundError(
                f"openai endpoint does not know this model ({status}): {detail}",
                status_code=status,
            )
        if status == 404:
            raise LLMNotFoundError(
                f"openai endpoint has nothing at this address (404): {detail}. "
                "The base URL must include the version segment, usually /v1",
                status_code=status,
            )
        if status == 429:
            raise LLMRateLimitError(
                f"openai rate-limited the call: {detail}",
                retry_after=retry_after_seconds(response),
            )
        if schema_rejected(complaint):
            raise LLMSchemaRejected(f"openai refused the schema: {detail}", status_code=status)
        if status < 500 and status not in _WORTH_RETRYING:
            raise LLMInvalidRequestError(
                f"openai refused the request ({status}): {detail}", status_code=status
            )
        raise LLMProviderError(f"openai returned {status}: {detail}", status_code=status)


# ----------------------------------------------------------------------
# Translation, kept outside the client so each piece is checkable alone
# ----------------------------------------------------------------------


def _interpret(body: Mapping[str, Any]) -> LLMResponse:
    """Translate one answer, keeping everything that explains it.

    The body is returned as *text*, never parsed into ``output``: the raw
    response is what gets stored, and an adapter that parsed it here would lose
    the malformed answer that explains a repair round.

    Raises one of ``_MALFORMED`` for a body that is not a completion; the
    caller turns that into a provider error.
    """
    choice = body["choices"][0]
    message = choice.get("message") or {}
    stop_reason = choice.get("finish_reason") or None
    return LLMResponse(
        text=str(message.get("content") or ""),
        refusal=_refusal(message.get("refusal"), stop_reason),
        usage=_usage(body.get("usage")),
        # Why it stopped, kept because "the answer was cut off" and "the answer
        # was wrong" are different problems with different fixes, and a body
        # that ends mid-string cannot tell them apart on its own.
        stop_reason=str(stop_reason) if stop_reason is not None else None,
    )


def _refusal(said: Any, stop_reason: Any) -> str | None:
    """Why the model declined, or the endpoint's filter stopped it, if either did."""
    if said:
        return str(said)
    if stop_reason == CONTENT_FILTER_STOP:
        # The endpoint's filter cut the answer off. Whatever text precedes it
        # is not an answer anyone chose to give, so it is a refusal, not a
        # result.
        return "the endpoint's content filter stopped the answer"
    return None


def _messages(request: LLMRequest) -> list[dict[str, str]]:
    """The conversation, with the rendered prompt last.

    A caller that built a conversation has it sent as one; a caller that rendered
    a single prompt sends one user message. Both, because a request carries
    either.
    """
    messages = [
        {"role": str(message.role), "content": message.content} for message in request.messages
    ]
    if request.prompt:
        messages.append({"role": "user", "content": request.prompt})
    return messages


def _sampling(runtime: RuntimeConfig, budget_parameter: str) -> dict[str, Any]:
    """Only the parameters the request actually set.

    Absent, never defaulted — see the module docstring. An adapter supplying its
    own temperature would make the recorded runtime config a lie by omission, and
    would break the reasoning models that reject sampling parameters outright.
    """
    settings: dict[str, Any] = {}
    if runtime.temperature is not None:
        settings["temperature"] = runtime.temperature
    if runtime.top_p is not None:
        settings["top_p"] = runtime.top_p
    if runtime.seed is not None:
        settings["seed"] = runtime.seed
    if runtime.max_output_tokens is not None:
        # ``max_completion_tokens`` unless this endpoint turned out to know only
        # ``max_tokens``: the latter is deprecated and is rejected outright by
        # the reasoning models, and the former is unknown to some older servers.
        settings[budget_parameter] = runtime.max_output_tokens
    if runtime.stop_sequences:
        settings["stop"] = list(runtime.stop_sequences)
    return settings


#: How Pydantic spells a reference into the root schema's ``$defs``.
_DEFS_PREFIX = "#/$defs/"

#: What a 400 says when the schema, rather than the request, was refused.
#:
#: Two markers because compatible servers surface different halves of the same
#: error object: some reduce it to ``message``, others stringify the whole
#: mapping, which is where ``code`` survives.
_SCHEMA_REJECTED = ("invalid_json_schema", "invalid schema for")


def schema_rejected(detail: str) -> bool:
    """Whether a 400 means the schema was refused rather than the request.

    Read off the message rather than a status code because the status cannot
    tell them apart — a malformed request and an unacceptable schema are both
    400, and only one of them is worth retrying.
    """
    lowered = detail.lower()
    return any(marker in lowered for marker in _SCHEMA_REJECTED)


#: JSON Schema keywords strict mode rejects outright, as opposed to ignoring.
#:
#: Every one of them is a *content* rule — how short a string may be, how few
#: items a list needs, what a number may not exceed. Strict mode constrains the
#: shape of the answer and declines to constrain its contents, so these are
#: dropped from what the provider is told rather than translated into something
#: it accepts. Nothing is lost by dropping them: the schema they came from is
#: still what parses the response, so ``min_length=1`` on a list is enforced on
#: the way in and becomes repair feedback exactly as it does under ``json_mode``.
_STRICT_UNSUPPORTED = frozenset(
    {
        "default",
        "minItems",
        "maxItems",
        "uniqueItems",
        "minLength",
        "maxLength",
        "pattern",
        "format",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "minProperties",
        "maxProperties",
        "patternProperties",
        #: Only reached when the mapping it constrains could not be expanded into
        #: explicit properties — see :func:`_expanded_mapping`. Dropping it loses
        #: the key constraint at the provider, which Pydantic still enforces on
        #: the way in; keeping it is a 400, which enforces nothing anywhere.
        "propertyNames",
    }
)


def strict_schema(schema: Any) -> Any:
    """A Pydantic JSON schema, rewritten into the subset strict mode accepts.

    Three rules, applied at every level including ``$defs``:

    **Every property is required.** Strict mode has no notion of an optional
    property — a schema that omits one is refused with a 400. Pydantic marks a
    field optional whenever it has a default, so those all have to be promoted. Promoted
    rather than made nullable: a field with a list default is answered by ``[]``
    and one with ``""`` by an empty string, both of which the model already
    parses back to the default. Nullability would mean teaching every consumer
    that ``None`` and ``()`` are the same thing.

    **Content constraints are stripped** — see :data:`_STRICT_UNSUPPORTED`.

    **A mapping keyed by an enum becomes its own keys.** Pydantic renders
    ``Mapping[SomeEnum, Value]`` as an open object: the value schema under
    ``additionalProperties`` and the permitted keys under ``propertyNames``.
    Strict mode accepts neither — it wants every key named as a property and
    ``additionalProperties: false`` — so the names are read off the enum and
    written out. The constraint is not weakened by this, it is
    stated in the spelling the provider understands; and it is the one rewrite
    here that *preserves* a constraint rather than deferring it to Pydantic,
    because a closed set of keys is exactly what strict mode is good at.

    Why this exists at all: without it ``native_schema`` is unusable here. Under
    ``json_mode`` the provider guarantees well-formed JSON and nothing about the
    fields, so a model that renames one produces a full-length answer that fails
    validation.
    """
    return _strict(schema, _definitions(schema))


def _definitions(schema: Any) -> dict[str, Any]:
    """The root schema's ``$defs``, which is where an enum's members live.

    Read once at the top and carried down, rather than looked up per node: by the
    time a nested ``propertyNames`` is reached its ``$ref`` still points at the
    root, and a node that only knows itself cannot follow it.
    """
    if not isinstance(schema, dict):
        return {}
    defs = schema.get("$defs")
    return defs if isinstance(defs, dict) else {}


#: Keywords whose value maps *names* to schemas. The names are the author's own
#: and are never keywords, so a property called ``format`` or ``default`` is
#: kept; only the schemas beneath the names are rewritten.
_NAMED_SCHEMAS = frozenset({"properties", "$defs", "definitions"})

#: Keywords whose value is data, not a schema, and is passed through untouched.
_LITERALS = frozenset({"enum", "const", "required"})


def _strict(schema: Any, defs: dict[str, Any]) -> Any:
    if isinstance(schema, list):
        return [_strict(item, defs) for item in schema]
    if not isinstance(schema, dict):
        return schema

    schema = _expanded_mapping(schema, defs)
    rewritten: dict[str, Any] = {}
    for key, value in schema.items():
        if key in _STRICT_UNSUPPORTED:
            continue
        if key in _NAMED_SCHEMAS and isinstance(value, dict):
            rewritten[key] = {name: _strict(member, defs) for name, member in value.items()}
        elif key in _LITERALS:
            rewritten[key] = value
        else:
            rewritten[key] = _strict(value, defs)
    properties = rewritten.get("properties")
    if isinstance(properties, dict):
        # Sorted, so the schema sent is byte-identical between calls: it is
        # recorded in the request snapshot, and two identical calls must not
        # read as two different ones.
        rewritten["required"] = sorted(properties)
        rewritten.setdefault("additionalProperties", False)
    return rewritten


def _expanded_mapping(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """An enum-keyed mapping written out as the properties strict mode wants.

    Returns ``schema`` unchanged when this is not one: a mapping whose keys are
    open, or whose values have no schema, has nothing to expand into, and its
    ``propertyNames`` is dropped by :data:`_STRICT_UNSUPPORTED` instead.

    The keys are sorted for the reason ``required`` is: the expanded schema is
    recorded in the request snapshot, and two identical calls must not read as
    two different ones because a mapping iterated in a different order.
    """
    names = _key_names(schema.get("propertyNames"), defs)
    values = schema.get("additionalProperties")
    if names is None or not isinstance(values, dict):
        return schema
    expanded = {key: value for key, value in schema.items() if key != "propertyNames"}
    expanded["properties"] = dict.fromkeys(names, values)
    expanded["additionalProperties"] = False
    return expanded


def _key_names(constraint: Any, defs: dict[str, Any]) -> list[str] | None:
    """The keys a ``propertyNames`` constraint permits, if it names a closed set.

    ``None`` for anything else — a pattern, a bare string type, a ``$ref`` to
    something that is not an enum. Only a closed set can be written out as
    properties, and guessing at an open one would send the provider a schema
    that forbids keys the application accepts.
    """
    if not isinstance(constraint, dict):
        return None
    members = constraint.get("enum")
    if members is None:
        ref = constraint.get("$ref")
        if isinstance(ref, str) and ref.startswith(_DEFS_PREFIX):
            target = defs.get(ref.removeprefix(_DEFS_PREFIX))
            members = target.get("enum") if isinstance(target, dict) else None
    if not isinstance(members, list) or not members:
        return None
    if not all(isinstance(member, str) for member in members):
        return None
    return sorted(members)


def _response_format(mode: StructuredOutputMode, request: LLMRequest) -> dict[str, Any] | None:
    """How the schema is enforced, in the provider's own spelling.

    ``NATIVE_SCHEMA`` with no schema to enforce degrades to asking for JSON
    rather than sending a malformed request. The provider would answer 400, which
    reads as a provider fault when it is a configuration mistake — and the
    recorded mode still says what was asked for, so the weaker constraint is
    visible rather than silent.
    """
    if mode is StructuredOutputMode.NATIVE_SCHEMA and request.output_schema:
        return {
            "type": "json_schema",
            "json_schema": {
                "name": request.schema_name or request.call_key or "response",
                "strict": True,
                "schema": strict_schema(request.output_schema),
            },
        }
    if mode in (StructuredOutputMode.NATIVE_SCHEMA, StructuredOutputMode.JSON_MODE):
        return {"type": "json_object"}
    return None


def _usage(raw: Any) -> TokenUsage:
    """Tokens as reported."""
    if not isinstance(raw, Mapping):
        return TokenUsage()
    return TokenUsage(
        input_tokens=int(raw.get("prompt_tokens") or 0),
        output_tokens=int(raw.get("completion_tokens") or 0),
        cached_input_tokens=_detail(raw, "prompt_tokens_details", "cached_tokens"),
        reasoning_tokens=_detail(raw, "completion_tokens_details", "reasoning_tokens"),
    )


def _detail(raw: Mapping[str, Any], block: str, key: str) -> int | None:
    """One figure out of a usage sub-object, or ``None`` if it was not reported.

    ``None`` rather than zero throughout. A provider that did not break the
    number out and one that broke it out as nothing are different facts, and only
    the second means "no cache hit".
    """
    detail = raw.get(block)
    if not isinstance(detail, Mapping) or key not in detail:
        return None
    return int(detail.get(key) or 0)


def _error_detail(response: httpx.Response) -> str:
    """The provider's own message, which is the useful half of a failure.

    Unbounded and unscrubbed: this is what the classification reads. Anything
    that leaves in an exception goes through ``safe_detail`` first.
    """
    try:
        body = response.json()
    except (ValueError, RecursionError):
        return response.text
    error = body.get("error") if isinstance(body, Mapping) else None
    return _error_text(error) if error else str(body)


def _error_text(error: Any) -> str:
    """An error object as one line: its message, and its code when it has one.

    The code is kept beside the message because it is the stable half — a
    server may reword "model not found" freely, and ``model_not_found`` stays.
    """
    if not isinstance(error, Mapping):
        return str(error)
    message = str(error.get("message") or error)
    code = error.get("code")
    return f"{message} [{code}]" if code else message


_MODEL_MISSING: Final = (
    "not found",
    "does not exist",
    "unknown model",
    "no such model",
    "invalid model",
    "not a valid model",
)


def _model_missing(status: int, complaint: str) -> bool:
    """Whether an error says the *model* is unknown, rather than the address.

    Both are usually 404, and they send a person to different fields: one to the
    model identifier, the other to the base URL. A 404 that mentions a model is
    about the model, since a wrong path is refused before any model is looked
    up. Some servers answer 400 instead, so that is read by its wording.
    """
    lowered = complaint.lower()
    if "model_not_found" in lowered:
        return True
    if status == 404:
        return "model" in lowered
    return status == 400 and "model" in lowered and any(m in lowered for m in _MODEL_MISSING)


def _model_ids(body: Mapping[str, Any]) -> tuple[str, ...]:
    """The ids out of a model listing, or the news that this is not one."""
    entries = body.get("data")
    if not isinstance(entries, list):
        raise ModelListUnavailable("this endpoint's model list is not in the expected form")
    return tuple(
        str(entry["id"]) for entry in entries if isinstance(entry, Mapping) and entry.get("id")
    )


def _stream_frame(line: str) -> dict[str, Any] | None:
    """One server-sent frame, or nothing when the line carries none."""
    if not line.startswith("data:"):
        return None
    payload = line[len("data:") :].strip()
    if not payload or payload == _DONE:
        return None
    try:
        frame = json.loads(payload)
    except (ValueError, RecursionError):
        return None
    return frame if isinstance(frame, dict) else None


def _is_done(line: str) -> bool:
    """Whether the line is the sentinel that ends a Chat Completions stream."""
    return line.startswith("data:") and line[len("data:") :].strip() == _DONE


class _StreamEnding:
    """What a stream says along the way that only counts at its end.

    The finish reason comes on one frame, a refusal in pieces and the usage on a
    frame of its own; the final chunk is these, together.
    """

    def __init__(self) -> None:
        self._stop_reason: str | None = None
        self._refusal: list[str] = []
        self._usage: TokenUsage | None = None

    @property
    def finished(self) -> bool:
        """Whether a frame has said why the model stopped."""
        return self._stop_reason is not None

    def take(self, frame: Mapping[str, Any]) -> StreamChunk | None:
        """Note what ``frame`` adds to the ending; the chunk of its text, if it has any."""
        choices = frame.get("choices") or []
        choice = choices[0] if choices else {}
        delta = choice.get("delta") or {}
        if delta.get("refusal"):
            self._refusal.append(str(delta["refusal"]))
        if choice.get("finish_reason"):
            self._stop_reason = str(choice["finish_reason"])
        if frame.get("usage"):
            self._usage = _usage(frame["usage"])
        text = str(delta.get("content") or "")
        return StreamChunk(text=text) if text else None

    def chunk(self) -> StreamChunk:
        return StreamChunk(
            usage=self._usage,
            stop_reason=self._stop_reason,
            refusal=_refusal("".join(self._refusal), self._stop_reason),
        )


__all__ = [
    "CHAT_PATH",
    "CLIENT_VERSION",
    "CONTENT_FILTER_STOP",
    "MODELS_PATH",
    "OpenAIClient",
    "OutputBudgetParameter",
    "schema_rejected",
    "strict_schema",
]
