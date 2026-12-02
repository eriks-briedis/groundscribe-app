"""What the trace routes share: the traces as they are told, and the reading behind them.

A project's routes and the settings' differ only in the scope they read, so each route is
this module's function over a scope.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from groundscribe.api.trace_schemas import (
    CallDetail,
    CallOut,
    OperationDetail,
    OperationList,
    OperationSummaryOut,
    Truncated,
)
from groundscribe.app.runtime import Runtime
from groundscribe.provenance.traces import Call, OperationSummary, Payload, Traces, TraceScope


def traces_of(session: Session, runtime: Runtime, scope: TraceScope) -> Traces:
    return Traces(session, runtime.blobs, scope)


def _milliseconds(started_at: datetime, completed_at: datetime | None) -> int | None:
    if completed_at is None:
        return None
    return max(0, round((completed_at - started_at).total_seconds() * 1000))


def summary_out(summary: OperationSummary) -> OperationSummaryOut:
    operation = summary.operation
    return OperationSummaryOut(
        id=operation.id,
        kind=operation.kind,
        status=operation.status,
        project_id=operation.project_id,
        article_id=operation.article_id,
        job_id=operation.job_id,
        started_at=operation.started_at,
        completed_at=operation.completed_at,
        duration_ms=_milliseconds(operation.started_at, operation.completed_at),
        call_count=summary.call_count,
        failed_call_count=summary.failed_call_count,
        input_tokens=summary.input_tokens,
        output_tokens=summary.output_tokens,
        error=operation.error,
    )


def call_out(call: Call) -> CallOut:
    found = call.invocation
    return CallOut(
        id=found.id,
        parent_call_id=found.parent_invocation_id,
        attempt_ordinal=found.attempt_ordinal,
        retry_type=found.retry_type,
        outcome=found.outcome,
        api_type=found.api_type,
        model=found.model,
        connection_name=call.connection_name,
        template_id=found.template_id,
        template_version=found.template_version,
        input_tokens=found.input_tokens,
        output_tokens=found.output_tokens,
        cached_input_tokens=found.cached_input_tokens,
        reasoning_tokens=found.reasoning_tokens,
        started_at=found.started_at,
        completed_at=found.completed_at,
        duration_ms=_milliseconds(found.started_at, found.completed_at),
        error_message=found.error_message,
        has_request=found.request_snapshot_id is not None,
        has_raw_response=found.raw_response_snapshot_id is not None,
        has_parsed_response=found.parsed_response_snapshot_id is not None,
    )


def operation_list(
    traces: Traces,
    *,
    before: str | None,
    limit: int,
    job_id: str | None,
    article_id: str | None,
) -> OperationList:
    page = traces.page(before=before, limit=limit, job_id=job_id, article_id=article_id)
    return OperationList(
        operations=[summary_out(found) for found in page.operations], next=page.next
    )


def operation_detail(traces: Traces, operation_id: str) -> OperationDetail:
    summary = traces.operation(operation_id)
    return OperationDetail(
        **summary_out(summary).model_dump(),
        calls=[call_out(call) for call in traces.calls(summary.operation)],
    )


def call_detail(traces: Traces, operation_id: str, call_id: str) -> CallDetail:
    call = traces.call(traces.operation(operation_id).operation, call_id)
    payloads = traces.payloads(call.invocation)
    return CallDetail(
        call=call_out(call),
        request=_value(payloads.request),
        raw_response=_value(payloads.raw_response),
        parsed_response=_value(payloads.parsed_response),
        truncated=Truncated(
            request=_cut(payloads.request),
            raw_response=_cut(payloads.raw_response),
            parsed_response=_cut(payloads.parsed_response),
        ),
    )


def _value(payload: Payload | None) -> object:
    return None if payload is None else payload.value


def _cut(payload: Payload | None) -> bool:
    return payload is not None and payload.truncated


__all__ = [
    "call_detail",
    "call_out",
    "operation_detail",
    "operation_list",
    "summary_out",
    "traces_of",
]
