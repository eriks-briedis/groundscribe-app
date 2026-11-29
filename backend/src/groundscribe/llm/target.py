"""Where one model call goes.

A :class:`ModelTarget` is the whole answer to "which model, how": the client to
send through and the settings to send. It is built by whoever knows the stored
connection — the generator is handed one per call and looks nothing up. There is
deliberately no second target on it: a call that fails is reported, never
quietly re-sent to some other model.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.protocol import LLMClient, RuntimeConfig


@dataclass(frozen=True)
class ModelTarget:
    """One model, reached through one client, with the settings to call it under.

    ``api_type`` labels the wire dialect the client speaks and is what a record
    stores; ``model`` is the exact id sent. ``connection_id`` names the stored
    connection this target was built from, when there was one, so an invocation
    can be traced back to it.
    """

    client: LLMClient
    api_type: str
    model: str
    structured_output_mode: StructuredOutputMode = StructuredOutputMode.NATIVE_SCHEMA
    max_output_tokens: int | None = None
    #: How much context each call may use. It matters on a locally hosted model,
    #: where the window is allocated per call: without it Ollama uses its own
    #: small default and silently drops whatever part of the prompt is over it.
    #: No saved connection names one, so the Ollama client sends its own
    #: default window when this is ``None``.
    context_window: int | None = None
    temperature: float | None = None
    timeout_seconds: float | None = None
    connection_id: str | None = None

    def runtime_config(
        self, *, structured_output_mode: StructuredOutputMode | None = None
    ) -> RuntimeConfig:
        """The settings one call is made, and recorded, under.

        ``structured_output_mode`` overrides the target's own for a call that
        wants no structure at all; everything else is the target's.
        """
        metadata = self.client.metadata
        return RuntimeConfig(
            provider=self.api_type,
            model=self.model,
            model_revision=metadata.model_revision,
            temperature=self.temperature,
            max_output_tokens=self.max_output_tokens,
            context_window=self.context_window,
            structured_output_mode=(
                self.structured_output_mode
                if structured_output_mode is None
                else structured_output_mode
            ),
            api_version=metadata.api_version,
            client_version=metadata.client_version,
            timeout_seconds=self.timeout_seconds,
            retry_policy=self.client.retry_policy,
        )


__all__ = ["ModelTarget"]
