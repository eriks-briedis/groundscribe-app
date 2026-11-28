"""The value objects a model call is described with.

Shared by the client layer, which sends them, and the recorder, which stores
them. One definition each, so the request that was sent and the request that
was recorded cannot drift apart.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    """One message in the sequence sent to a model, with its role."""

    model_config = ConfigDict(frozen=True)

    role: str
    content: str


class ToolDefinition(BaseModel):
    """A tool as *offered* to the model, versioned.

    Recorded even when the model never calls it: the set of tools on offer
    changes what the model does, so a request without them is not the request
    that was sent.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    version: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False


class TokenUsage(BaseModel):
    """What one model call consumed.

    ``cached_input_tokens`` and ``reasoning_tokens`` are ``None`` when the
    provider did not report them: a provider that did not break the number out
    and one that broke it out as nothing are different facts.

    Neither is subtracted from ``input_tokens`` or ``output_tokens``: providers
    report them as components of those totals, and a record that quietly
    redefined the totals would disagree with the provider's own figures.
    """

    model_config = ConfigDict(frozen=True)

    input_tokens: int = 0
    output_tokens: int = 0
    #: Input tokens served from the provider's prompt cache, if it said.
    cached_input_tokens: int | None = None
    #: Output tokens spent on reasoning rather than on the answer, if it said.
    reasoning_tokens: int | None = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class EffectiveRequest(BaseModel):
    """Everything needed to reissue a model call exactly as it was made.

    Template id and version, the rendered prompt and the variables it was
    rendered from, the full message sequence with roles, the tool definitions
    supplied, the structured-output schema, and provider-specific request
    config.

    ``redacted`` marks the persisted form. It is not decoration: a reader must be
    able to tell a stored request (secrets removed) from the live one, rather
    than assuming byte-identity with what crossed the wire.
    """

    template_id: str
    template_version: str
    rendered_prompt: str
    template_variables: dict[str, Any] = Field(default_factory=dict)
    messages: list[Message] = Field(default_factory=list)
    tool_definitions: list[ToolDefinition] = Field(default_factory=list)
    output_schema: dict[str, Any] | None = None
    output_schema_version: int | None = None
    provider_config: dict[str, Any] = Field(default_factory=dict)
    redacted: bool = False


__all__ = ["EffectiveRequest", "Message", "TokenUsage", "ToolDefinition"]
