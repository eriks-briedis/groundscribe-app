"""A key put through every path: nowhere it may not be.

Like the account audit, this looks for the key in everything that was
produced rather than in the places a leak is expected: each response body,
every row of both tables, and everything logged.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from sqlalchemy import text

from account_helpers import Browser, SteppedClock
from connection_helpers import (
    Clients,
    Handler,
    not_an_answer,
    refusing,
    run_test,
    save,
    saved,
    unreachable,
    working_endpoint,
)
from groundscribe.app.runtime import Runtime
from groundscribe.connections.targets import prepare_model
from groundscribe.llm.fake import FakeLLMClient
from llm_helpers import TEMPLATE, VALID, Assessment, write_templates
from log_helpers import Captured

#: Recognisable, and with the characters an endpoint that echoes a request back escapes.
AUDITED = "sk-audit-Zq7+Kx/9f3a7c1e5b2d4086"


@pytest.fixture(autouse=True)
def no_pause_before_a_second_try(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("groundscribe.llm.connection_test.RETRY_PAUSE_SECONDS", 0.0)


def _echoing(status: int) -> Handler:
    return refusing(status, f"Refused {AUDITED}")


def _echoing_escaped(request: httpx.Request) -> httpx.Response:
    return httpx.Response(400, text=f"bad request: key={quote(AUDITED, safe='')}")


def _echoing_json(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        400,
        json={"echo": (json.loads(request.content) if request.content else {}) | {"key": AUDITED}},
    )


def _network_error(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"cannot reach {request.url} with {AUDITED}", request=request)


def _broken_off(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadError(f"connection reset while sending {AUDITED}", request=request)


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(f"timed out while sending {AUDITED}", request=request)


def _model_missing(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        404, json={"error": {"message": f"No model for {AUDITED}", "code": "model_not_found"}}
    )


BRANCHES: dict[str, Handler] = {
    "success": working_endpoint,
    "auth rejected": _echoing(401),
    "forbidden": _echoing(403),
    "not found": _echoing(404),
    "model not found": _model_missing,
    "rate limited": _echoing(429),
    "server error": _echoing(500),
    "bad request": _echoing(400),
    "refused schema": _echoing_json,
    "escaped echo": _echoing_escaped,
    "network error": _network_error,
    "connection refused": unreachable,
    "connection broken off": _broken_off,
    "timeout": _timeout,
    "malformed response": lambda request: not_an_answer(request),
}


def _database_text(runtime: Runtime) -> str:
    """Every column of every row of the two tables, as text."""
    with runtime.read_transaction() as session:
        rows = [
            tuple(row)
            for table in ("model_connections", "connection_tests")
            for row in session.execute(text(f"SELECT * FROM {table}"))
        ]
    return json.dumps(rows, default=str)


def _logged(captured: Captured) -> str:
    return captured.received() + " ".join(str(line) for line in captured.lines())


def _bodies(browser: Browser) -> str:
    return "\n".join(response.text for response in browser.history)


def _nowhere(runtime: Runtime, captured: Captured, browser: Browser) -> None:
    assert len(browser.history) > 1
    assert AUDITED not in _bodies(browser)
    assert AUDITED not in _database_text(runtime)
    assert AUDITED not in _logged(captured)
    assert quote(AUDITED, safe="") not in _bodies(browser) + _database_text(runtime) + _logged(
        captured
    )


def test_saving_puts_the_key_in_no_response_row_or_log(
    writer: Browser, runtime: Runtime, captured: Captured
) -> None:
    saved(writer, api_key=AUDITED)
    saved(writer, api_key=None, keep_api_key=True, name="Renamed")
    writer.get("/settings/model-connection")
    save(writer, api_key=AUDITED, base_url="ftp://api.example.com")
    save(writer, api_key=f"{AUDITED}\nsecond-line")

    _nowhere(runtime, captured, writer)
    assert any(event == "connection.saved" for event in captured.events())


@pytest.mark.parametrize("branch", BRANCHES)
def test_a_test_puts_the_key_in_no_response_row_or_log_whatever_the_endpoint_does(
    writer: Browser, runtime: Runtime, captured: Captured, clients: Clients, branch: str
) -> None:
    clients.handler = BRANCHES[branch]

    response = run_test(writer, api_key=AUDITED)

    assert response.status_code == 200, response.text
    saved(writer, api_key=AUDITED, test_id=response.json()["test_id"])
    _nowhere(runtime, captured, writer)
    assert "connection.tested" in captured.events()


@pytest.mark.parametrize("branch", ["auth rejected", "not found"])
def test_the_key_travels_to_an_endpoint_that_quotes_it_back_and_the_report_does_not(
    writer: Browser, clients: Clients, branch: str
) -> None:
    """Otherwise the audit above could pass because nothing was ever echoed."""
    clients.handler = BRANCHES[branch]

    report = run_test(writer, api_key=AUDITED).json()["report"]

    assert {request.headers["authorization"] for request in clients.requests} == {
        f"Bearer {AUDITED}"
    }
    assert report["checks"][0]["status"] == "failed"
    assert report["checks"][0]["detail"]


def test_re_testing_with_the_stored_key_puts_it_in_no_response_row_or_log(
    writer: Browser, runtime: Runtime, captured: Captured, clients: Clients
) -> None:
    saved(writer, api_key=AUDITED)
    clients.handler = _echoing(401)

    response = run_test(writer, api_key=None, keep_api_key=True)

    assert response.status_code == 200
    assert [built.api_key for built in clients.built] == [AUDITED]
    _nowhere(runtime, captured, writer)


def test_a_refusal_before_any_call_does_not_repeat_the_key(
    writer: Browser, runtime: Runtime, captured: Captured, app: object
) -> None:
    for overrides in ({"model": ""}, {"base_url": "ftp://x"}, {"name": ""}, {"api_type": "x"}):
        assert run_test(writer, api_key=AUDITED, **overrides).status_code == 422

    _nowhere(runtime, captured, writer)


async def test_a_prepared_model_puts_the_key_in_no_record_row_or_log(
    writer: Browser, runtime: Runtime, captured: Captured, tmp_path: Path
) -> None:
    write_templates(tmp_path / "prompts")
    saved(writer, api_key=AUDITED)
    user = writer.user()
    assert user is not None
    with runtime.read_transaction() as session:
        prepared = prepare_model(session, runtime, user["id"])
    client = FakeLLMClient()
    client.script_response(TEMPLATE, VALID)
    operation = runtime.recorder().start_operation(kind="check_claims", user_id=user["id"])

    await prepared.generator.generate(
        operation,
        replace(prepared.target, client=client),
        template_id=TEMPLATE,
        variables={"claim": f"My key is {AUDITED}"},
        schema=Assessment,
    )

    assert AUDITED in client.received_requests[0].messages[-1].content
    with runtime.read_transaction() as session:
        everything = json.dumps(
            [
                tuple(row)
                for table in ("model_invocations", "operations")
                for row in session.execute(text(f"SELECT * FROM {table}"))
            ],
            default=str,
        )
    stored = "".join(
        path.read_bytes().decode(errors="replace")
        for path in tmp_path.rglob("*")
        if path.is_file() and "blobs" in path.parts
    )
    assert AUDITED not in everything + stored + _logged(captured)
    assert "REDACTED" in stored


def test_the_audit_covers_every_way_a_check_can_end(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    """Otherwise a branch could be dropped from the table above and nothing would say so."""
    seen: set[str] = set()
    for handler in BRANCHES.values():
        clients.handler = handler
        clock.advance(minutes=1)
        report = run_test(writer, api_key=AUDITED).json()["report"]
        seen |= {f"{check['name']}:{check['status']}" for check in report["checks"]}

    assert {
        "reachable:works",
        "reachable:failed",
        "reachable:inconclusive",
        "completion:failed",
        "completion:works",
    } <= seen
