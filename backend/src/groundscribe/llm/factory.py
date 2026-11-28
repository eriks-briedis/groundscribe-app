"""From what a person entered to a client that can be called.

One function and one closed enum. There is deliberately no registry and no
plugin mechanism: the set of dialects is the set of adapters in this package,
and adding one is a code change that comes with its tests.

Everything a client needs arrives as an argument. Nothing is read from the
environment, and there is no default address: a call goes to the endpoint that
was entered or it does not go anywhere. The one thing the installation decides,
and the environment tells, is where an endpoint may be
(:class:`~groundscribe.llm.endpoint.EndpointPolicy`).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

import httpx

from groundscribe.llm.adapters.anthropic import AnthropicClient
from groundscribe.llm.adapters.ollama import OllamaClient
from groundscribe.llm.adapters.openai import OpenAIClient
from groundscribe.llm.endpoint import (
    EndpointPolicy,
    EndpointValidationError,
    check_endpoint_allowed,
    validate_api_key,
    validate_base_url,
)
from groundscribe.llm.protocol import LLMClient

#: How long one generation may take when the connection names no limit.
DEFAULT_TIMEOUT_SECONDS: Final = 600.0


class ApiType(StrEnum):
    """The wire dialects a connection can speak."""

    OPENAI_COMPATIBLE = "openai_compatible"
    ANTHROPIC = "anthropic"
    OLLAMA = "ollama"

    @property
    def label(self) -> str:
        """What the dialect is called where a person chooses it."""
        return _LABELS[self]

    @property
    def base_url_hint(self) -> str:
        """An example of the form the base URL takes — a hint, never a default."""
        return _BASE_URL_HINTS[self]


_LABELS: Final = {
    ApiType.OPENAI_COMPATIBLE: "OpenAI-compatible (Chat Completions)",
    ApiType.ANTHROPIC: "Anthropic (Messages API)",
    ApiType.OLLAMA: "Ollama (native API)",
}

_BASE_URL_HINTS: Final = {
    ApiType.OPENAI_COMPATIBLE: "https://api.example.com/v1",
    ApiType.ANTHROPIC: "https://api.anthropic.com",
    ApiType.OLLAMA: "http://localhost:11434",
}


def build_client(
    api_type: ApiType | str,
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
    transport: httpx.AsyncBaseTransport | None = None,
    endpoints: EndpointPolicy | None = None,
) -> LLMClient:
    """The client for one connection.

    Raises :class:`~groundscribe.llm.endpoint.EndpointValidationError` when a
    value cannot be used as entered, or the installation does not allow the
    address; the message is written for the person who entered it.

    ``endpoints`` is where the installation lets a connection point: the
    ``GROUNDSCRIBE_MODEL_ENDPOINTS`` setting unless a caller says otherwise.
    ``transport`` exists for tests, which hand in a scripted one.
    """
    dialect = _api_type(api_type)
    name = _model(model)
    key = validate_api_key(api_key) or None
    if not timeout > 0:
        raise EndpointValidationError("The timeout must be a positive number of seconds.")
    check_endpoint_allowed(
        validate_base_url(base_url), EndpointPolicy.from_env() if endpoints is None else endpoints
    )

    if dialect is ApiType.OPENAI_COMPATIBLE:
        return OpenAIClient(
            model=name, base_url=base_url, api_key=key, timeout_seconds=timeout, transport=transport
        )
    if dialect is ApiType.ANTHROPIC:
        return AnthropicClient(
            model=name, base_url=base_url, api_key=key, timeout_seconds=timeout, transport=transport
        )
    return OllamaClient(
        model=name, base_url=base_url, api_key=key, timeout_seconds=timeout, transport=transport
    )


def _api_type(value: ApiType | str) -> ApiType:
    try:
        return ApiType(value)
    except ValueError:
        known = ", ".join(member.value for member in ApiType)
        raise EndpointValidationError(f"Unknown API type. Choose one of: {known}.") from None


def _model(value: str) -> str:
    name = value.strip()
    if not name:
        raise EndpointValidationError("Enter the model identifier.")
    if not name.isprintable():
        raise EndpointValidationError("The model identifier contains characters it cannot have.")
    return name


__all__ = ["DEFAULT_TIMEOUT_SECONDS", "ApiType", "build_client"]
