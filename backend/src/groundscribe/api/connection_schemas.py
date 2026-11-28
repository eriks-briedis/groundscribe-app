"""The shapes the model connection routes accept and return.

No response model has a field for the API key, nor for anything derived from
it: a connection says only whether it has one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

from groundscribe.llm.connection_test import (
    CheckName,
    CheckStatus,
    StructuredAttemptOutcome,
)
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.llm.factory import ApiType

#: A bound on free text, far above any valid value. The real rules live in the
#: connections package, which answers with a sentence and the name of the input.
Text = Annotated[str, Field(max_length=1024)]

#: Longer, because keys are: still a bound, not a rule.
Secret = Annotated[str, Field(max_length=4096)]


class ApiTypeOut(BaseModel):
    """One API dialect a connection can speak."""

    id: str
    label: str
    #: An example of the form the base URL takes. A hint, never a default.
    base_url_hint: str


class CheckOut(BaseModel):
    """One capability, as the test found it."""

    name: CheckName
    status: CheckStatus
    #: One sentence for the person: what works, or what to change.
    detail: str
    needed_for: str
    duration_ms: int | None


class StructuredAttemptOut(BaseModel):
    mode: StructuredOutputMode
    outcome: StructuredAttemptOutcome


class ConnectionReportOut(BaseModel):
    """What a connection test found. The model list is not part of it."""

    model: str
    #: Always all five checks, in the order of :class:`CheckName`.
    checks: list[CheckOut]
    #: Reachable, completes, and has some structured-output mode that works.
    usable: bool
    structured_output_mode: StructuredOutputMode | None
    structured_output_attempts: list[StructuredAttemptOut]
    streaming: bool
    #: How the client had to adapt to this endpoint, one sentence each.
    notes: list[str]
    model_calls: int
    total_ms: int


class ModelConnectionOut(BaseModel):
    """The user's saved connection."""

    id: str
    name: str
    api_type: ApiType
    base_url: str
    model: str
    has_api_key: bool
    #: What the last test found for exactly these settings; null until one has
    #: been saved with them, and again as soon as they change.
    structured_output_mode: StructuredOutputMode | None
    streaming: bool | None
    tested_at: datetime | None
    test_report: ConnectionReportOut | None
    created_at: datetime
    updated_at: datetime


class CurrentConnection(BaseModel):
    """``connection`` is null until the user has saved one."""

    connection: ModelConnectionOut | None


class SaveConnectionRequest(BaseModel):
    name: Text
    #: One of ``GET /settings/api-types``; anything else is refused with 422 and ``field``.
    api_type: Text
    base_url: Text
    #: A key replaces the stored one. Null or empty leaves none, unless ``keep_api_key``.
    api_key: Secret | None
    #: Keep the stored key when ``api_key`` is null or empty.
    keep_api_key: bool = False
    model: Text
    #: A test of exactly these settings, made within the last hour, whose findings to save.
    test_id: Text | None = None


class ConnectionTestRequest(BaseModel):
    #: Accepted so the whole form can be sent; only checked, never stored.
    name: Text | None = None
    api_type: Text
    base_url: Text
    api_key: Secret | None
    #: Use the stored key when ``api_key`` is null or empty.
    keep_api_key: bool = False
    model: Text


class ConnectionTestOut(BaseModel):
    """A test's report, and the id that lets Save attach it."""

    test_id: str
    report: ConnectionReportOut
    #: What the endpoint listed, for an optional model picker. Not stored.
    model_ids: list[str]


__all__ = [
    "ApiTypeOut",
    "CheckOut",
    "ConnectionReportOut",
    "ConnectionTestOut",
    "ConnectionTestRequest",
    "CurrentConnection",
    "ModelConnectionOut",
    "SaveConnectionRequest",
    "StructuredAttemptOut",
]
