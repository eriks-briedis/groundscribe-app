"""The routes that read the traces of model calls: the list, an operation, a call."""

from __future__ import annotations

import base64
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import event, select
from sqlalchemy.engine import Engine

from account_helpers import Browser
from connection_helpers import saved
from groundscribe.app.runtime import Runtime
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.provenance import traces
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus
from groundscribe.storage.blob_store import BlobStore
from project_helpers import create_article, create_project
from trace_helpers import (
    ANSWER,
    PROMPT,
    START,
    base,
    connection_named,
    ids_of,
    listed,
    read,
    request,
    trace,
    user_id,
)

# ---------------------------------------------------------------- the list


def test_the_list_is_newest_first_and_adds_up_what_each_operation_did(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    older = trace(runtime, user_id=me, project_id=project, job_id="job-1", at=START)
    newer = trace(
        runtime,
        user_id=me,
        project_id=project,
        job_id="job-2",
        kind="draft_article",
        at=START + timedelta(hours=1),
        retried=True,
        status=OperationStatus.FAILED,
    )

    page = listed(writer, project)

    assert ids_of(page) == [newer.operation.id, older.operation.id]
    assert page["next"] is None
    assert page["operations"][0] == {
        "id": newer.operation.id,
        "kind": "draft_article",
        "status": "failed",
        "project_id": project,
        "article_id": None,
        "job_id": "job-2",
        "started_at": "2026-03-01T10:00:01Z",
        "completed_at": "2026-03-01T10:00:04Z",
        "duration_ms": 3000,
        "call_count": 2,
        "failed_call_count": 1,
        "input_tokens": 100,
        "output_tokens": 20,
        "error": "The check stopped: no answer.",
    }
    assert (page["operations"][1]["call_count"], page["operations"][1]["failed_call_count"]) == (
        1,
        0,
    )


def test_an_operation_still_running_has_no_end_and_no_duration(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    trace(runtime, user_id=user_id(writer), project_id=project, status=None)

    (running,) = listed(writer, project)["operations"]

    assert (running["status"], running["completed_at"], running["duration_ms"]) == (
        "running",
        None,
        None,
    )


def test_an_operation_without_calls_is_listed_with_nothing_added_up(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    runtime.recorder().start_operation(
        kind="check_claims", user_id=user_id(writer), project_id=project
    )

    (found,) = listed(writer, project)["operations"]

    assert [found[name] for name in ("call_count", "failed_call_count", "input_tokens")] == [
        0,
        0,
        0,
    ]


def test_a_kind_this_version_does_not_know_is_listed_as_it_was_stored(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    trace(runtime, user_id=user_id(writer), project_id=project, kind="summarise_sources")

    assert [found["kind"] for found in listed(writer, project)["operations"]] == [
        "summarise_sources"
    ]


def test_the_pages_follow_one_another_without_repeating_or_skipping_an_operation(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    # Two of them start at the same moment: the page may end between them.
    moments = [START + timedelta(minutes=minute) for minute in (0, 1, 2, 2, 3)]
    made = [trace(runtime, user_id=me, project_id=project, at=moment) for moment in moments]
    newest_first = [
        found.operation.id
        for found in sorted(made, key=lambda t: (t.operation.started_at, t.operation.id))[::-1]
    ]

    first = listed(writer, project, limit=2)
    second = listed(writer, project, limit=2, before=first["next"])
    third = listed(writer, project, limit=2, before=second["next"])

    assert [ids_of(page) for page in (first, second, third)] == [
        newest_first[:2],
        newest_first[2:4],
        newest_first[4:],
    ]
    assert (first["next"] is None, second["next"] is None, third["next"] is None) == (
        False,
        False,
        True,
    )


def test_a_page_that_ends_exactly_at_the_end_of_the_list_has_no_next(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    for minute in range(2):
        trace(
            runtime,
            user_id=user_id(writer),
            project_id=project,
            at=START + timedelta(minutes=minute),
        )

    assert listed(writer, project, limit=2)["next"] is None


def test_the_list_holds_fifty_operations_to_a_page_unless_asked_for_another_number(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    recorder = runtime.recorder()
    for _ in range(51):
        recorder.start_operation(kind="check_claims", user_id=user_id(writer), project_id=project)

    page = listed(writer, project)

    assert (len(page["operations"]), page["next"] is None) == (50, False)
    assert len(listed(writer, project, limit=100)["operations"]) == 51


@pytest.mark.parametrize("limit", [0, 101, -1])
def test_a_page_size_outside_one_to_a_hundred_is_refused(
    writer: Browser, runtime: Runtime, limit: int
) -> None:
    project = create_project(writer)["id"]

    for route in (base(project), base()):
        assert writer.get(route, params={"limit": limit}).status_code == 422


def _cursor(text: str) -> str:
    """What a client would hand back if it made up a place in the list, in the form of one."""
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "x",
        "not base64 at all!",
        "bm8tYmFy",
        "MjAyNi0wMy0wMXxh",
        # Instants whose conversion to UTC is outside the calendar.
        _cursor("0001-01-01T00:00:00+05:00|x"),
        _cursor("9999-12-31T23:59:59-05:00|x"),
        # An identifier no database could be asked about.
        _cursor("2026-03-01T09:00:00+00:00|a\x00b"),
        _cursor("2026-03-01T09:00:00+00:00|"),
    ],
)
def test_a_place_in_the_list_that_no_page_gave_is_refused_with_a_sentence(
    writer: Browser, cursor: str
) -> None:
    refused = writer.get(base(), params={"before": cursor})

    assert refused.status_code == 422
    assert refused.json() == {
        "detail": "This is not a place in the list. Start again from the top.",
        "field": "before",
    }


def test_a_place_the_list_gave_is_accepted_in_any_zone_it_is_written_in(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    older = trace(runtime, user_id=user_id(writer), project_id=project)
    newer = trace(
        runtime, user_id=user_id(writer), project_id=project, at=START + timedelta(hours=1)
    )

    place = _cursor(f"{newer.operation.started_at.isoformat()}|{newer.operation.id}")
    zoned = _cursor(f"2026-03-01T12:00:00+02:00|{newer.operation.id}")

    assert ids_of(listed(writer, project, before=place)) == [older.operation.id]
    assert ids_of(listed(writer, project, before=zoned)) == [older.operation.id]


def test_an_identifier_with_a_nul_in_it_names_nothing_and_is_never_asked_of_the_database(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project, job_id="job-1")
    call = made.calls[0].id

    for route in (base(), base(project)):
        refused = writer.get(route, params={"job_id": "job-1\x00"})
        assert (refused.status_code, refused.json()) == (
            422,
            {"detail": "This is not the id of a job.", "field": "job_id"},
        )
        refused = writer.get(route, params={"article_id": "article-1\x00"})
        assert (refused.status_code, refused.json()) == (
            422,
            {"detail": "This is not the id of an article.", "field": "article_id"},
        )
        assert writer.get(f"{route}/%00").status_code == 404
        assert writer.get(f"{route}/{made.operation.id}%00").status_code == 404
        assert writer.get(f"{route}/{made.operation.id}/calls/%00").status_code == 404
        assert writer.get(f"{route}/{made.operation.id}/calls/{call}%00").status_code == 404
    assert read(writer, made.operation.id, call).status_code == 200


def test_the_list_can_be_limited_to_what_ran_for_one_job(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    wanted = trace(runtime, user_id=me, project_id=project, job_id="job-1")
    trace(runtime, user_id=me, project_id=project, job_id="job-2", at=START + timedelta(minutes=1))
    trace(runtime, user_id=me, project_id=project, job_id=None, at=START + timedelta(minutes=2))

    assert ids_of(listed(writer, project, job_id="job-1")) == [wanted.operation.id]
    assert ids_of(listed(writer, job_id="job-1")) == [wanted.operation.id]
    assert listed(writer, project, job_id="no-such-job") == {"operations": [], "next": None}


def test_every_operation_says_which_article_it_worked_on_and_none_for_work_for_no_article(
    writer: Browser, runtime: Runtime
) -> None:
    made = create_project(writer)
    project, article = made["id"], made["article"]["id"]
    me = user_id(writer)
    on_article = trace(runtime, user_id=me, project_id=project, article_id=article)
    on_project = trace(runtime, user_id=me, project_id=project, at=START + timedelta(minutes=1))

    page = listed(writer, project)

    assert {found["id"]: found["article_id"] for found in page["operations"]} == {
        on_article.operation.id: article,
        on_project.operation.id: None,
    }
    assert read(writer, on_article.operation.id, project_id=project).json()["article_id"] == article


def test_the_list_can_be_limited_to_what_ran_for_one_article(
    writer: Browser, runtime: Runtime
) -> None:
    made = create_project(writer)
    project, first = made["id"], made["article"]["id"]
    second = create_article(writer, made, title="Another article")["id"]
    me = user_id(writer)
    wanted = trace(runtime, user_id=me, project_id=project, article_id=first)
    trace(
        runtime,
        user_id=me,
        project_id=project,
        article_id=second,
        at=START + timedelta(minutes=1),
    )
    trace(runtime, user_id=me, project_id=project, at=START + timedelta(minutes=2))

    assert ids_of(listed(writer, project, article_id=first)) == [wanted.operation.id]
    assert ids_of(listed(writer, article_id=first)) == [wanted.operation.id]
    assert listed(writer, project, article_id="no-such-article") == {
        "operations": [],
        "next": None,
    }
    assert len(listed(writer, project)["operations"]) == 3


def test_an_article_of_another_project_limits_the_list_to_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    mine, other = create_project(writer), create_project(writer)
    me = user_id(writer)
    trace(runtime, user_id=me, project_id=mine["id"], article_id=mine["article"]["id"])
    elsewhere = trace(
        runtime,
        user_id=me,
        project_id=other["id"],
        article_id=other["article"]["id"],
        at=START + timedelta(minutes=1),
    )

    assert listed(writer, mine["id"], article_id=other["article"]["id"]) == {
        "operations": [],
        "next": None,
    }
    assert ids_of(listed(writer, other["id"], article_id=other["article"]["id"])) == [
        elsewhere.operation.id
    ]


def test_the_job_and_the_article_filters_keep_only_what_both_name(
    writer: Browser, runtime: Runtime
) -> None:
    made = create_project(writer)
    project, article = made["id"], made["article"]["id"]
    me = user_id(writer)
    wanted = trace(runtime, user_id=me, project_id=project, article_id=article, job_id="job-1")
    trace(
        runtime,
        user_id=me,
        project_id=project,
        article_id=article,
        job_id="job-2",
        at=START + timedelta(minutes=1),
    )

    assert ids_of(listed(writer, project, article_id=article, job_id="job-1")) == [
        wanted.operation.id
    ]
    assert listed(writer, project, article_id=article, job_id="job-3")["operations"] == []


def test_a_list_costs_the_same_number_of_queries_however_many_operations_it_holds(
    writer: Browser, runtime: Runtime, file_engine: Engine
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    statements: list[str] = []

    def count(*_: Any) -> None:
        statements.append("one")

    def queries() -> int:
        statements.clear()
        event.listen(file_engine, "before_cursor_execute", count)
        try:
            listed(writer, project)
            listed(writer)
        finally:
            event.remove(file_engine, "before_cursor_execute", count)
        return len(statements)

    trace(runtime, user_id=me, project_id=project)
    few = queries()
    for minute in range(1, 25):
        trace(
            runtime,
            user_id=me,
            project_id=project,
            at=START + timedelta(minutes=minute),
            retried=True,
        )

    assert queries() == few


# ---------------------------------------------------------------- whose they are


def test_a_project_lists_its_own_and_the_settings_list_all_of_the_users_including_work_for_none(
    writer: Browser, runtime: Runtime
) -> None:
    mine, other = (create_project(writer)["id"] for _ in range(2))
    me = user_id(writer)
    here = trace(runtime, user_id=me, project_id=mine, at=START)
    elsewhere = trace(runtime, user_id=me, project_id=other, at=START + timedelta(minutes=1))
    nowhere = trace(runtime, user_id=me, project_id=None, at=START + timedelta(minutes=2))

    assert ids_of(listed(writer, mine)) == [here.operation.id]
    assert ids_of(listed(writer)) == [
        nowhere.operation.id,
        elsewhere.operation.id,
        here.operation.id,
    ]


def test_an_operation_of_another_project_is_not_found_through_this_one(
    writer: Browser, runtime: Runtime
) -> None:
    mine, other = (create_project(writer)["id"] for _ in range(2))
    elsewhere = trace(runtime, user_id=user_id(writer), project_id=other)
    call = elsewhere.calls[0].id

    for response in (
        read(writer, elsewhere.operation.id, project_id=mine),
        read(writer, elsewhere.operation.id, call, project_id=mine),
    ):
        assert (response.status_code, response.json()) == (404, {"detail": "No such operation."})
    assert read(writer, elsewhere.operation.id, project_id=other).status_code == 200
    assert read(writer, elsewhere.operation.id).status_code == 200


def test_an_operation_that_belongs_to_nobody_is_listed_and_found_by_nobody(
    admin: Browser, writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    orphan = trace(runtime, user_id=None, project_id=project)

    for browser in (admin, writer):
        assert listed(browser)["operations"] == []
        assert read(browser, orphan.operation.id).status_code == 404
        assert read(browser, orphan.operation.id, orphan.calls[0].id).status_code == 404
    assert listed(writer, project)["operations"] == []


def test_somebody_elses_traces_are_neither_listed_nor_found_not_even_by_an_administrator(
    admin: Browser, writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    theirs = trace(runtime, user_id=user_id(writer), project_id=project)
    call = theirs.calls[0].id

    for browser in (admin, writer2):
        assert listed(browser)["operations"] == []
        assert read(browser, theirs.operation.id).status_code == 404
        assert read(browser, theirs.operation.id, call).status_code == 404
        assert listed(browser, project_id=None, job_id="job-1")["operations"] == []
        assert browser.get(base(project)).status_code == 404
        assert read(browser, theirs.operation.id, project_id=project).status_code == 404
        assert read(browser, theirs.operation.id, call, project_id=project).status_code == 404
    assert read(writer, theirs.operation.id, call).status_code == 200


def test_a_call_is_found_only_through_the_operation_it_belongs_to(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    first = trace(runtime, user_id=user_id(writer), project_id=project)
    second = trace(
        runtime, user_id=user_id(writer), project_id=project, at=START + timedelta(minutes=1)
    )

    wrong = read(writer, first.operation.id, second.calls[0].id)

    assert (wrong.status_code, wrong.json()) == (404, {"detail": "No such model call."})
    assert read(writer, first.operation.id, "no-such-call").status_code == 404
    assert read(writer, "no-such-operation").status_code == 404


# ---------------------------------------------------------------- an operation and its calls


def test_an_operation_has_its_calls_in_order_with_a_retry_after_the_call_it_retries(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project, retried=True)
    refused, answered = made.calls

    detail = read(writer, made.operation.id, project_id=project).json()

    assert [found["id"] for found in detail["calls"]] == [refused.id, answered.id]
    assert [
        (c["attempt_ordinal"], c["retry_type"], c["parent_call_id"]) for c in detail["calls"]
    ] == [
        (1, None, None),
        (2, "rate_limit", refused.id),
    ]
    assert detail["calls"][0] == {
        "id": refused.id,
        "parent_call_id": None,
        "attempt_ordinal": 1,
        "retry_type": None,
        "outcome": "rate_limited",
        "api_type": "openai_compatible",
        "model": "example-model",
        "connection_name": None,
        "template_id": "check_claims",
        "template_version": "v1",
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_input_tokens": None,
        "reasoning_tokens": None,
        "started_at": "2026-03-01T09:00:02Z",
        "completed_at": "2026-03-01T09:00:02Z",
        "duration_ms": 0,
        "error_message": "the endpoint asked to wait",
        "has_request": True,
        "has_raw_response": False,
        "has_parsed_response": False,
    }
    assert detail["calls"][1]["outcome"] == "accepted"
    assert [detail["calls"][1][name] for name in ("input_tokens", "output_tokens")] == [100, 20]
    assert [detail["calls"][1][name] for name in ("cached_input_tokens", "reasoning_tokens")] == [
        60,
        5,
    ]
    assert [detail["calls"][1][name] for name in ("has_raw_response", "has_parsed_response")] == [
        True,
        True,
    ]
    summary = {key: value for key, value in detail.items() if key != "calls"}
    assert summary == listed(writer, project)["operations"][0]


def test_a_call_names_its_connection_while_it_exists_and_nothing_after(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    saved(writer, name="My endpoint")
    made = trace(
        runtime,
        user_id=user_id(writer),
        project_id=project,
        connection_id=connection_named(runtime, user_id(writer)),
    )

    def named() -> str | None:
        found = read(writer, made.operation.id).json()["calls"][0]["connection_name"]
        return str(found) if found is not None else None

    assert named() == "My endpoint"
    assert writer.delete("/settings/model-connection").status_code == 204
    assert named() is None


def test_a_connection_of_another_user_is_never_named(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    saved(writer2, name="Not the writer's")
    made = trace(
        runtime,
        user_id=user_id(writer),
        project_id=project,
        connection_id=connection_named(runtime, user_id(writer2)),
    )

    assert read(writer, made.operation.id).json()["calls"][0]["connection_name"] is None


# ---------------------------------------------------------------- one call


def test_a_call_returns_the_request_and_both_responses_as_they_were_stored(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project)
    (call,) = made.calls

    found = read(writer, made.operation.id, call.id, project_id=project).json()

    assert found["call"]["id"] == call.id
    assert found["request"] == {
        "template_id": "check_claims",
        "template_version": "v1",
        "rendered_prompt": PROMPT,
        "template_variables": {"claim": "6 of 10 tests passed"},
        "messages": [
            {"role": "system", "content": "You check claims against sources."},
            {"role": "user", "content": PROMPT},
        ],
        "output_schema": {"type": "object"},
        "output_schema_version": None,
        "provider_config": {"provider": "openai_compatible", "model": "example-model"},
        "redacted": True,
    }
    assert found["raw_response"] == ANSWER
    assert found["parsed_response"] == {"verdict": "supports"}
    assert found["truncated"] == {"request": False, "raw_response": False, "parsed_response": False}
    assert read(writer, made.operation.id, call.id).json() == found


def test_a_response_that_was_not_recorded_is_null(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project, retried=True)

    found = read(writer, made.operation.id, made.calls[0].id).json()

    assert (found["raw_response"], found["parsed_response"]) == (None, None)
    assert found["request"]["rendered_prompt"] == PROMPT
    assert found["truncated"] == {"request": False, "raw_response": False, "parsed_response": False}


def test_a_payload_over_the_limit_is_cut_and_says_so_instead_of_failing(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project, prompt="p" * 4000)
    monkeypatch.setattr(traces, "MAX_PAYLOAD_BYTES", 1000)

    found = read(writer, made.operation.id, made.calls[0].id).json()

    # A request is an object, which cannot be cut and still be one: its text is, from the start.
    assert isinstance(found["request"], str)
    assert len(found["request"]) == 1000
    assert found["request"].startswith('{"messages":[{"content":"You check claims')
    assert found["raw_response"] == ANSWER
    assert found["truncated"] == {"request": True, "raw_response": False, "parsed_response": False}


def test_a_response_over_the_limit_is_cut_as_the_text_it_is(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = create_project(writer)["id"]
    me = user_id(writer)
    recorder = runtime.recorder()
    operation = recorder.start_operation(kind="draft_article", user_id=me, project_id=project)
    long = "é" * 600 + "\n" + "z" * 100
    call = recorder.record_model_invocation(
        operation,
        request=request(),
        api_type="openai_compatible",
        model="example-model",
        outcome=InvocationOutcome.ACCEPTED,
        raw_response=long,
    )
    monkeypatch.setattr(traces, "MAX_PAYLOAD_BYTES", 1001)

    found = read(writer, operation.id, call.id).json()

    # Cut on the bytes, and never in the middle of a letter.
    assert found["raw_response"] == "é" * 500
    assert found["truncated"]["raw_response"] is True
    assert found["truncated"]["request"] is False


def test_a_payload_whose_bytes_are_gone_is_null_rather_than_an_error(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(runtime, user_id=user_id(writer), project_id=project)
    with runtime.read_transaction() as session:
        digests = set(session.scalars(select(ArtifactSnapshot.content_hash)))
    assert isinstance(runtime.blobs, BlobStore)
    for digest in digests:
        runtime.blobs.delete(digest)

    found = read(writer, made.operation.id, made.calls[0].id).json()

    assert (found["request"], found["raw_response"], found["parsed_response"]) == (None, None, None)
    assert found["call"]["has_request"] is True


def test_what_the_call_page_returns_is_what_the_recorder_redacted(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)["id"]
    made = trace(
        runtime,
        user_id=user_id(writer),
        project_id=project,
        prompt="Use Authorization: Bearer abcdefghijkl123456 and api_key=hunter2hunter2.",
    )

    shown = read(writer, made.operation.id, made.calls[0].id).text

    assert "abcdefghijkl123456" not in shown and "hunter2hunter2" not in shown
    assert "[REDACTED:" in shown


def test_the_listing_and_the_reading_need_a_session(browser: Browser) -> None:
    for path in (
        "/settings/traces",
        "/settings/traces/x",
        "/settings/traces/x/calls/y",
        "/projects/p/traces",
        "/projects/p/traces/x",
        "/projects/p/traces/x/calls/y",
    ):
        assert browser.get(path).status_code == 401
    assert browser.delete("/projects/p/traces").status_code == 401
    assert browser.delete("/settings/traces").status_code == 401
