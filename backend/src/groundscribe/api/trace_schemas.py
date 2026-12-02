"""The shapes the routes for the traces of model calls return."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel

from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType


class OperationSummaryOut(BaseModel):
    """One operation, such as a draft or a claim check, and what its calls add up to."""

    id: str
    #: What it was, as the application names it: ``draft_article``, ``check_claims``,
    #: ``propose_edits``, ``revise_article``, ``review_article`` or ``test_connection``. A
    #: kind a later version adds is shown as stored.
    kind: str
    status: OperationStatus
    #: The project it worked on; ``null`` for work that belongs to none, and once the
    #: project has been deleted.
    project_id: str | None
    #: The article it worked on; ``null`` for work that belongs to none (reading a source,
    #: testing a connection), for what was recorded before articles were kept apart from
    #: projects and was not work on an article, and once the article has been deleted.
    article_id: str | None
    #: The background job it ran for, to link a job to its calls; ``null`` when it ran for
    #: none, and for everything recorded before jobs were kept.
    job_id: str | None
    started_at: datetime
    #: ``null`` while it runs, and for work a stopped worker left unfinished.
    completed_at: datetime | None
    duration_ms: int | None
    call_count: int
    #: The calls that did not end as ``accepted``, retries and repairs included.
    failed_call_count: int
    input_tokens: int
    output_tokens: int
    #: Why it failed, as a sentence; ``null`` unless it did.
    error: str | None


class OperationList(BaseModel):
    """A page of operations, newest first."""

    operations: list[OperationSummaryOut]
    #: Hand this back as ``before`` for the page after this one; ``null`` on the last page.
    next: str | None


class CallOut(BaseModel):
    """One call to a model, including each attempt that failed."""

    id: str
    #: The call this one retries or repairs; ``null`` for a first attempt.
    parent_call_id: str | None
    attempt_ordinal: int
    #: Why this call was made after another one failed; ``null`` for a first attempt.
    retry_type: RetryType | None
    outcome: InvocationOutcome
    api_type: str
    model: str
    #: The name of the connection the call went through; ``null`` when it was removed since, or
    #: when the call was made while testing one that was not saved.
    connection_name: str | None
    template_id: str
    template_version: str
    input_tokens: int
    output_tokens: int
    #: Parts of the two totals above, ``null`` when the endpoint did not say.
    cached_input_tokens: int | None
    reasoning_tokens: int | None
    started_at: datetime
    completed_at: datetime | None
    duration_ms: int | None
    error_message: str | None
    has_request: bool
    has_raw_response: bool
    has_parsed_response: bool


class OperationDetail(OperationSummaryOut):
    """An operation with its calls, in the order they were made."""

    calls: list[CallOut]


class Truncated(BaseModel):
    """Which of a call's payloads were cut because they were too long."""

    request: bool
    raw_response: bool
    parsed_response: bool


class CallDetail(BaseModel):
    """One call with what it sent and what came back, as stored.

    Secrets were removed before anything was stored, and a ``[REDACTED:...]`` marker stands
    where one was. A payload over 2 MB is cut, and its ``truncated`` is ``true``: an object
    or a list is then returned as the first part of its JSON text, a string as its first part.
    """

    call: CallOut
    #: The request as sent to the model: ``template_id``, ``template_version``,
    #: ``rendered_prompt``, ``template_variables``, ``messages`` (each with a ``role`` and
    #: ``content``), ``output_schema`` and its version, ``provider_config`` and ``redacted``.
    #: ``null`` when none was recorded.
    request: Any | None
    #: What the model answered, before it was read: a string of text, or ``null`` when nothing
    #: came back.
    raw_response: Any | None
    #: The answer read as the structured value it was asked to be; ``null`` when it was prose,
    #: or did not parse.
    parsed_response: Any | None
    truncated: Truncated


__all__ = [
    "CallDetail",
    "CallOut",
    "OperationDetail",
    "OperationList",
    "OperationSummaryOut",
    "Truncated",
]
