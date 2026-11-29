"""LLM client interfaces and provider adapters.

The narrow :class:`~groundscribe.llm.protocol.LLMClient` protocol is at the
centre: callers import from here, never from a provider SDK. Adapters live in
:mod:`groundscribe.llm.adapters` — the one package permitted to know a provider
exists. A client is built from what a person entered by
:func:`~groundscribe.llm.factory.build_client`, and probed by
:func:`groundscribe.llm.connection_test.test_connection`.
"""

from __future__ import annotations

from groundscribe.llm.capabilities import ModelLister
from groundscribe.llm.endpoint import (
    EndpointPolicy,
    EndpointValidationError,
    check_endpoint_allowed,
    validate_base_url,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMAuthenticationError,
    LLMContextOverflow,
    LLMError,
    LLMInvalidRequestError,
    LLMModelNotFoundError,
    LLMNetworkError,
    LLMNotFoundError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
    ModelListUnavailable,
)
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.protocol import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    RuntimeConfig,
    StreamChunk,
    TokenUsage,
)
from groundscribe.llm.target import ModelTarget

__all__ = [
    "ApiType",
    "EndpointPolicy",
    "EndpointValidationError",
    "LLMAuthenticationError",
    "LLMClient",
    "LLMContextOverflow",
    "LLMError",
    "LLMInvalidRequestError",
    "LLMModelNotFoundError",
    "LLMNetworkError",
    "LLMNotFoundError",
    "LLMProviderError",
    "LLMRateLimitError",
    "LLMRequest",
    "LLMResponse",
    "LLMSchemaRejected",
    "LLMTimeoutError",
    "ModelListUnavailable",
    "ModelLister",
    "ModelTarget",
    "ProviderMetadata",
    "RetryPolicy",
    "RuntimeConfig",
    "StreamChunk",
    "StructuredOutputMode",
    "TokenUsage",
    "build_client",
    "check_endpoint_allowed",
    "validate_base_url",
]
