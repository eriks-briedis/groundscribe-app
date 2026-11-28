"""LLM client interfaces and provider adapters.

The narrow :class:`~groundscribe.llm.protocol.LLMClient` protocol is at the
centre: callers import from here, never from a provider SDK. Adapters live in
:mod:`groundscribe.llm.adapters` — the one package permitted to know a provider
exists.
"""

from __future__ import annotations

from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.errors import (
    LLMError,
    LLMNetworkError,
    LLMProviderError,
    LLMRateLimitError,
    LLMSchemaRejected,
    LLMTimeoutError,
)
from groundscribe.llm.protocol import (
    LLMClient,
    LLMRequest,
    LLMResponse,
    ProviderMetadata,
    RetryPolicy,
    RuntimeConfig,
    StreamChunk,
    TokenUsage,
    ToolCall,
)
from groundscribe.llm.target import ModelTarget

__all__ = [
    "LLMClient",
    "LLMError",
    "LLMNetworkError",
    "LLMProviderError",
    "LLMRateLimitError",
    "LLMRequest",
    "LLMResponse",
    "LLMSchemaRejected",
    "LLMTimeoutError",
    "ModelTarget",
    "ProviderMetadata",
    "RetryPolicy",
    "RuntimeConfig",
    "StreamChunk",
    "StructuredOutputMode",
    "TokenUsage",
    "ToolCall",
]
