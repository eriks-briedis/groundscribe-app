"""What the trace tests share: traces written as the application writes them, and the routes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from account_helpers import Browser, ClientResponse
from groundscribe.app.runtime import Runtime
from groundscribe.connections.models import ModelConnection
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus, RetryType
from groundscribe.provenance.models import ModelInvocation, Operation
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.schemas import EffectiveRequest, Message, TokenUsage

START = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)

#: The request every recorded call carries, so a test can look for its words.
PROMPT = "Does the source say 6 of 10 tests passed?"
ANSWER = '{"verdict": "supports"}'


class Ticking:
    """A clock that moves one second each time it is read, from a start the test chooses."""

    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now


@dataclass(frozen=True)
class Traced:
    """An operation as it was recorded, and the calls beneath it."""

    operation: Operation
    calls: list[ModelInvocation]


def request(prompt: str = PROMPT) -> EffectiveRequest:
    return EffectiveRequest(
        template_id="check_claims",
        template_version="v1",
        rendered_prompt=prompt,
        template_variables={"claim": "6 of 10 tests passed"},
        messages=[
            Message(role="system", content="You check claims against sources."),
            Message(role="user", content=prompt),
        ],
        output_schema={"type": "object"},
        provider_config={"provider": "openai_compatible", "model": "example-model"},
    )


def trace(
    runtime: Runtime,
    *,
    user_id: str | None,
    project_id: str | None = None,
    article_id: str | None = None,
    job_id: str | None = None,
    kind: str = "check_claims",
    at: datetime = START,
    retried: bool = False,
    status: OperationStatus | None = OperationStatus.SUCCEEDED,
    connection_id: str | None = None,
    prompt: str = PROMPT,
) -> Traced:
    """An operation with one accepted call, or with a failed one and the retry that answered.

    ``status`` is how it ended; ``None`` leaves it running.
    """
    recorder = ProvenanceRecorder(runtime.transaction, runtime.blobs, clock=Ticking(at))
    operation = recorder.start_operation(
        kind=kind, user_id=user_id, project_id=project_id, article_id=article_id, job_id=job_id
    )
    shared: dict[str, Any] = {
        "request": request(prompt),
        "api_type": "openai_compatible",
        "model": "example-model",
        "model_connection_id": connection_id,
    }
    calls: list[ModelInvocation] = []
    if retried:
        calls.append(
            recorder.record_model_invocation(
                operation,
                outcome=InvocationOutcome.RATE_LIMITED,
                error_message="the endpoint asked to wait",
                **shared,
            )
        )
    calls.append(
        recorder.record_model_invocation(
            operation,
            outcome=InvocationOutcome.ACCEPTED,
            raw_response=ANSWER,
            parsed_response={"verdict": "supports"},
            usage=TokenUsage(
                input_tokens=100, output_tokens=20, cached_input_tokens=60, reasoning_tokens=5
            ),
            parent=calls[0] if retried else None,
            retry_type=RetryType.RATE_LIMIT if retried else None,
            **shared,
        )
    )
    if status is OperationStatus.FAILED:
        operation = recorder.fail_operation(operation, error="The check stopped: no answer.")
    elif status is OperationStatus.SUCCEEDED:
        operation = recorder.finish_operation(operation)
    return Traced(operation, calls)


def connection_named(runtime: Runtime, user_id: str) -> str:
    """The id of the user's saved connection."""
    with runtime.read_transaction() as session:
        return session.scalars(
            select(ModelConnection.id).where(ModelConnection.user_id == user_id)
        ).one()


def user_id(browser: Browser) -> str:
    me = browser.user()
    assert me is not None
    return str(me["id"])


def listed(browser: Browser, project_id: str | None = None, **query: Any) -> dict[str, Any]:
    """A page of the list, from the project's route or, without a project, the settings'."""
    response = browser.get(base(project_id), params=query)
    assert response.status_code == 200, response.text
    return dict(response.json())


def ids_of(page: dict[str, Any]) -> list[str]:
    return [found["id"] for found in page["operations"]]


def base(project_id: str | None = None) -> str:
    return "/settings/traces" if project_id is None else f"/projects/{project_id}/traces"


def read(
    browser: Browser, operation_id: str, call_id: str | None = None, project_id: str | None = None
) -> ClientResponse:
    tail = f"/{operation_id}" + (f"/calls/{call_id}" if call_id else "")
    return browser.get(base(project_id) + tail)
