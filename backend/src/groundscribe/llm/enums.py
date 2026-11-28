"""LLM-layer enumerations.

Provider-neutral by construction. Every provider spells structured output
differently, and recording each provider's own word for it would make two
records from two providers incomparable. These names describe *how the schema
was enforced*, which is the part a reader of a record needs.
"""

from __future__ import annotations

from enum import StrEnum


class StructuredOutputMode(StrEnum):
    """How a structured response was constrained.

    The mode changes what a failure means: an invalid enum under
    ``NATIVE_SCHEMA`` says the provider's own constraint engine let it through,
    while the same failure under ``PROMPTED`` says only that the model ignored an
    instruction.
    """

    NATIVE_SCHEMA = "native_schema"
    JSON_MODE = "json_mode"
    PROMPTED = "prompted"
    NONE = "none"
