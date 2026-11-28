"""What a client may offer beyond the core protocol.

:class:`~groundscribe.llm.protocol.LLMClient` is the part every client must
implement. Everything here is optional by specification, so each capability is a
small protocol of its own: a caller asks ``isinstance(client, ModelLister)``
rather than calling a method that might not be there, and a client that lacks
one is still a complete client.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from groundscribe.llm.enums import StructuredOutputMode

#: Every way a schema can be enforced, strongest first. What a client is assumed
#: to distinguish when it does not say otherwise.
ALL_STRUCTURED_OUTPUT_MODES: tuple[StructuredOutputMode, ...] = (
    StructuredOutputMode.NATIVE_SCHEMA,
    StructuredOutputMode.JSON_MODE,
    StructuredOutputMode.PROMPTED,
)


@runtime_checkable
class ModelLister(Protocol):
    """A client whose endpoint can say which models it serves."""

    async def list_models(self) -> tuple[str, ...]:
        """The model ids on offer.

        Raises :class:`~groundscribe.llm.errors.ModelListUnavailable` when the
        endpoint has no such listing.
        """
        ...


@runtime_checkable
class DeclaresStructuredOutputModes(Protocol):
    """A client that says which structured-output modes its dialect tells apart.

    A dialect with no JSON mode of its own sends the same request under
    ``JSON_MODE`` as under ``PROMPTED``; leaving it out here keeps a connection
    test from reporting a mode that is not a distinct feature.
    """

    @property
    def structured_output_modes(self) -> tuple[StructuredOutputMode, ...]:
        """The distinct modes, strongest first."""
        ...


@runtime_checkable
class ReportsCompatibility(Protocol):
    """A client that says how it had to adapt to the endpoint it met.

    An optional feature an endpoint lacks is worked around *and reported*: each
    note is one plain sentence naming what the endpoint did not accept and what
    is done instead.
    """

    @property
    def compatibility_notes(self) -> tuple[str, ...]:
        """One sentence per adaptation made so far, in the order they happened."""
        ...


__all__ = [
    "ALL_STRUCTURED_OUTPUT_MODES",
    "DeclaresStructuredOutputModes",
    "ModelLister",
    "ReportsCompatibility",
]
