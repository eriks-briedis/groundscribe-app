"""Model adapters — the only place a provider's wire format may be known.

One adapter per wire dialect, each built from constructor arguments alone. They
are deliberately *not* built on a shared HTTP base class: the dialects differ in
exactly the places a shared layer would paper over (how an output budget is
spelled, how a schema is enforced), and a setting silently dropped in
translation is worse than two modules that each say what they send.
"""

from __future__ import annotations

from groundscribe.llm.adapters.ollama import OllamaClient
from groundscribe.llm.adapters.openai import OpenAIClient

__all__ = ["OllamaClient", "OpenAIClient"]
