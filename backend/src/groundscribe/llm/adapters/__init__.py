"""Model adapters — the only place a provider's wire format may be known.

One adapter per wire dialect, each built from constructor arguments alone. They
are deliberately *not* built on a shared HTTP base class: the dialects differ in
exactly the places a shared layer would paper over (how an output budget is
spelled, how a schema is enforced), and a setting silently dropped in
translation is worse than two modules that each say what they send.

What they do share is :mod:`groundscribe.llm.endpoint`: the precautions owed to
an address somebody typed in (no redirects, bounded waits, a scrubbed and
truncated error body) are the same for every dialect, and must not be able to
differ between them.
"""

from __future__ import annotations

from groundscribe.llm.adapters.anthropic import AnthropicClient
from groundscribe.llm.adapters.ollama import OllamaClient
from groundscribe.llm.adapters.openai import OpenAIClient

__all__ = ["AnthropicClient", "OllamaClient", "OpenAIClient"]
