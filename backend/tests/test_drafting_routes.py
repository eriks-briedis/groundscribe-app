"""Asking for a draft over HTTP, reading where drafting stands, and stopping one."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from checking_helpers import EVAL_NOTES
from connection_helpers import saved
from drafting_helpers import (
    ARTICLE,
    DRAFT,
    add_source,
    article_id_of,
    ask,
    draft,
    drafting_worker,
    job_of,
    jobs,
    new_project,
    say,
    state,
)
from groundscribe.app.runtime import Runtime
from groundscribe.drafting.limits import MAX_DRAFTS_PER_MINUTE
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.fake import InjectableFailure
from project_helpers import article_path, create_article
from streaming_helpers import StreamingClient

CONNECT_FIRST = {"detail": "Add a model connection in Settings first.", "field": "connection"}
NOTHING_TO_DRAFT_FROM = {
    "detail": "Say what the article should cover, or add a source to draft from.",
    "field": "pointers",
}
UNKNOWN_SOURCE = {
    "detail": "One of the chosen sources is not in this project.",
    "field": "source_ids",
}

# ---------------------------------------------------------------- asking


def test_a_draft_is_refused_without_a_saved_model_connection(
    writer: Browser, runtime: Runtime
) -> None:
    project = new_project(writer)

    response = ask(writer, project, pointers="Why the eval failed")

    assert (response.status_code, response.json()) == (409, CONNECT_FIRST)
    assert jobs(runtime, article_id_of(project)) == []


def test_a_draft_is_queued_for_the_owner_the_project_and_the_article_and_answers_with_its_job(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)

    response = ask(writer, project, pointers="Why the eval failed")

    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    (job,) = jobs(runtime, article_id_of(project))
    me = writer.user()
    assert me is not None
    assert (job.id, job.kind, job.status) == (
        response.json()["job_id"],
        "draft_article",
        JobStatus.PENDING,
    )
    assert (job.user_id, job.project_id, job.article_id, job.dedupe_key) == (
        me["id"],
        project["id"],
        article_id_of(project),
        f"draft:{article_id_of(project)}",
    )
    assert writer.get(f"/jobs/{job.id}").json()["status"] == "pending"


def test_the_brief_is_stored_stripped_with_empty_entries_as_none_and_the_default_length(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)

    ask(
        writer,
        project,
        pointers="  Why the eval failed \n",
        notes="",
        reader="   ",
        voice=None,
    )

    (job,) = jobs(runtime, article_id_of(project))
    assert job.payload == {
        "pointers": "Why the eval failed",
        "notes": None,
        "reader": None,
        "length": "medium",
        "voice": None,
        "source_ids": None,
    }


def test_every_part_of_the_brief_reaches_the_job(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)

    ask(
        writer,
        project,
        pointers="Why the eval failed",
        notes="I expected better.",
        reader="Engineers who run evals",
        length="short",
        voice="Dry and plain",
        source_ids=[],
    )

    (job,) = jobs(runtime, article_id_of(project))
    assert job.payload == {
        "pointers": "Why the eval failed",
        "notes": "I expected better.",
        "reader": "Engineers who run evals",
        "length": "short",
        "voice": "Dry and plain",
        "source_ids": [],
    }


async def test_a_source_named_twice_is_named_once(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)
    notes = await add_source(runtime, writer, project["id"])

    ask(writer, project, source_ids=[notes["id"], notes["id"]])

    assert jobs(runtime, article_id_of(project))[0].payload["source_ids"] == [notes["id"]]


# ---------------------------------------------------------------- what a draft needs


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"pointers": "", "notes": "  "},
        {"reader": "Engineers", "voice": "Dry", "length": "long"},
    ],
)
def test_a_request_that_says_nothing_with_no_source_to_go_on_is_refused(
    writer: Browser, runtime: Runtime, body: dict[str, Any]
) -> None:
    saved(writer)
    project = new_project(writer)

    response = ask(writer, project, **body)

    assert (response.status_code, response.json()) == (422, NOTHING_TO_DRAFT_FROM)
    assert jobs(runtime, article_id_of(project)) == []


@pytest.mark.parametrize("body", [{"pointers": "Why"}, {"notes": "I expected better."}])
def test_pointers_or_notes_alone_are_enough_to_draft_without_any_source(
    writer: Browser, runtime: Runtime, body: dict[str, Any]
) -> None:
    saved(writer)
    project = new_project(writer)

    assert ask(writer, project, **body).status_code == 202


async def test_a_source_with_text_is_enough_to_draft_from(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(runtime, writer, project["id"])

    assert ask(writer, project).status_code == 202


async def test_a_source_with_text_is_no_use_when_the_request_chooses_none_of_them(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(runtime, writer, project["id"])

    response = ask(writer, project, source_ids=[])

    assert (response.status_code, response.json()) == (422, NOTHING_TO_DRAFT_FROM)


async def test_sources_without_text_to_send_do_not_count(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(
        runtime, writer, project["id"], "old-draft.md", EVAL_NOTES.encode(), role="draft"
    )
    await add_source(runtime, writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    await add_source(runtime, writer, project["id"], "waiting.md", b"Not read yet.\n", read=False)

    response = ask(writer, project)

    assert (response.status_code, response.json()) == (422, NOTHING_TO_DRAFT_FROM)


async def test_a_source_that_is_not_ready_is_skipped_and_not_an_error(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    waiting = await add_source(
        runtime, writer, project["id"], "waiting.md", b"Not yet.\n", read=False
    )

    response = ask(writer, project, pointers="Why", source_ids=[waiting["id"]])

    assert response.status_code == 202


async def test_a_source_of_another_project_or_that_does_not_exist_is_refused(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    elsewhere = await add_source(runtime, writer, new_project(writer)["id"])
    mine = await add_source(runtime, writer, project["id"])

    for chosen in ([elsewhere["id"]], ["no-such-source"], [mine["id"], elsewhere["id"]]):
        response = ask(writer, project, pointers="Why", source_ids=chosen)
        assert (response.status_code, response.json()) == (422, UNKNOWN_SOURCE)

    assert jobs(runtime, article_id_of(project)) == []


@pytest.mark.parametrize(
    "body",
    [
        {"pointers": "x" * 8001},
        {"notes": "x" * 8001},
        {"reader": "x" * 501},
        {"voice": "x" * 2001},
        {"length": "epic"},
        {"source_ids": "all"},
    ],
)
def test_a_request_outside_the_limits_is_refused(
    writer: Browser, runtime: Runtime, body: dict[str, Any]
) -> None:
    saved(writer)
    project = new_project(writer)

    response = ask(writer, project, **({"pointers": "Why"} | body))

    assert response.status_code == 422
    assert jobs(runtime, article_id_of(project)) == []


def test_the_longest_entries_allowed_are_taken(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)

    response = ask(
        writer,
        project,
        pointers="x" * 8000,
        notes="y" * 8000,
        reader="z" * 500,
        voice="v" * 2000,
    )

    assert response.status_code == 202


def test_an_article_that_does_not_exist_or_is_under_another_project_is_not_found(
    writer: Browser,
) -> None:
    saved(writer)
    project = new_project(writer)
    nowhere = "/projects/no-such-project/articles/no-such-article/draft"
    missing = f"/projects/{project['id']}/articles/no-such-article/draft"
    elsewhere = f"/projects/no-such-project/articles/{article_id_of(project)}/draft"

    for path in (nowhere, missing, elsewhere):
        assert writer.post(path, json={"pointers": "Why"}).status_code == 404
        assert writer.get(path).status_code == 404
        assert writer.delete(path).status_code == 404


def test_another_users_article_is_not_found_and_nothing_is_queued(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    saved(writer2)
    project = new_project(writer)

    assert ask(writer2, project, pointers="Why").status_code == 404
    assert writer2.get(f"{article_path(project)}/draft").status_code == 404
    assert writer2.delete(f"{article_path(project)}/draft").status_code == 404
    assert jobs(runtime, article_id_of(project)) == []


def test_a_request_without_the_forgery_token_is_refused(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)
    token = writer.csrf_token()
    assert token

    refused = writer.http.post(f"{article_path(project)}/draft", json={"pointers": "Why"})
    refused_delete = writer.http.delete(f"{article_path(project)}/draft")

    assert (refused.status_code, refused_delete.status_code) == (403, 403)
    assert jobs(runtime, article_id_of(project)) == []


# ---------------------------------------------------------------- one draft at a time


def test_a_draft_already_waiting_is_answered_instead_of_making_another(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    first = ask(writer, project, pointers="Why the eval failed").json()["job_id"]

    again = ask(writer, project, pointers="Something else entirely", length="long")

    assert (again.status_code, again.json()) == (202, {"job_id": first})
    (only,) = jobs(runtime, article_id_of(project))
    assert only.payload["pointers"] == "Why the eval failed"


def test_a_draft_already_running_is_answered_instead_of_making_another(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    running = ask(writer, project, pointers="Why").json()["job_id"]
    with runtime.transaction() as session:
        assert JobQueue(session).claim(worker_id="w1") is not None

    again = ask(writer, project, pointers="Why again")

    assert (again.status_code, again.json()) == (202, {"job_id": running})
    assert len(jobs(runtime, article_id_of(project))) == 1


def test_a_live_draft_is_answered_even_when_the_limit_has_been_reached(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    for _ in range(MAX_DRAFTS_PER_MINUTE - 1):
        ask(writer, project, pointers="Why")
        writer.delete(f"{article_path(project)}/draft")
    live = ask(writer, project, pointers="Why").json()["job_id"]

    again = ask(writer, project, pointers="Why")

    assert (again.status_code, again.json()) == (202, {"job_id": live})


async def test_a_new_draft_is_taken_once_the_last_one_has_ended(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)
    first = await draft(check_runtime, writer, project, pointers="Why")
    clock.advance(seconds=1)

    second = ask(writer, project, pointers="Why")

    assert second.json()["job_id"] != first.id
    assert [job.status for job in jobs(check_runtime, article_id_of(project))] == [
        JobStatus.SUCCEEDED,
        JobStatus.PENDING,
    ]


def test_only_five_drafts_a_minute_are_taken_for_one_article(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    for _ in range(MAX_DRAFTS_PER_MINUTE):
        assert ask(writer, project, pointers="Why").status_code == 202
        assert writer.delete(f"{article_path(project)}/draft").status_code == 204
        clock.advance(seconds=5)

    refused = ask(writer, project, pointers="Why")

    assert MAX_DRAFTS_PER_MINUTE == 5
    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "35")
    assert refused.json() == {
        "detail": "Too many drafts in a short time. Wait a moment and try again."
    }
    assert len(jobs(runtime, article_id_of(project))) == MAX_DRAFTS_PER_MINUTE
    clock.advance(seconds=36)
    assert ask(writer, project, pointers="Why").status_code == 202


def test_the_limit_is_per_article(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    busy = new_project(writer)
    sibling = create_article(writer, busy)
    for _ in range(MAX_DRAFTS_PER_MINUTE):
        ask(writer, busy, pointers="Why")
        writer.delete(f"{article_path(busy)}/draft")

    assert ask(writer, busy, pointers="Why").status_code == 429
    assert ask(writer, busy, article=sibling, pointers="Why").status_code == 202


# ---------------------------------------------------------------- stopping one


def test_a_draft_that_is_waiting_is_cancelled_and_never_runs(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    asked = ask(writer, project, pointers="Why").json()["job_id"]

    response = writer.delete(f"{article_path(project)}/draft")

    assert (response.status_code, response.content) == (204, b"")
    assert job_of(runtime, asked).status is JobStatus.CANCELLED
    assert state(writer, project) == {"running_job_id": None, "last": None}


def test_a_draft_that_is_running_is_cancelled(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)
    asked = ask(writer, project, pointers="Why").json()["job_id"]
    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")

    assert writer.delete(f"{article_path(project)}/draft").status_code == 204

    assert job_of(runtime, asked).status is JobStatus.CANCELLED
    assert state(writer, project)["running_job_id"] is None


def test_stopping_when_nothing_is_running_is_still_204(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    project = new_project(writer)

    assert writer.delete(f"{article_path(project)}/draft").status_code == 204
    assert writer.delete(f"{article_path(project)}/draft").status_code == 204


def test_stopping_one_article_leaves_the_draft_of_another_running(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    mine = new_project(writer)
    sibling = create_article(writer, mine)
    ask(writer, mine, pointers="Why")
    kept = ask(writer, mine, article=sibling, pointers="Why").json()["job_id"]

    writer.delete(f"{article_path(mine)}/draft")

    assert job_of(runtime, kept).status is JobStatus.PENDING


def test_a_draft_can_be_asked_for_again_after_one_was_cancelled(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)
    first = ask(writer, project, pointers="Why").json()["job_id"]
    writer.delete(f"{article_path(project)}/draft")

    second = ask(writer, project, pointers="Why")

    assert second.status_code == 202
    assert second.json()["job_id"] != first


# ---------------------------------------------------------------- where drafting stands


def test_with_no_draft_there_is_nothing_running_and_nothing_last(writer: Browser) -> None:
    project = new_project(writer)

    assert state(writer, project) == {"running_job_id": None, "last": None}


def test_a_draft_that_is_waiting_or_running_is_shown_by_its_job(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    project = new_project(writer)

    waiting = ask(writer, project, pointers="Why").json()["job_id"]
    assert state(writer, project) == {"running_job_id": waiting, "last": None}

    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")
    assert state(writer, project) == {"running_job_id": waiting, "last": None}


async def test_the_last_draft_is_the_article_the_newest_finished_job_wrote(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    say(drafter)

    job = await draft(
        check_runtime,
        writer,
        project,
        pointers="Why the eval failed",
        length="short",
        voice=" Dry ",
    )

    assert job.completed_at is not None
    assert state(writer, project) == {
        "running_job_id": None,
        "last": {
            "job_id": job.id,
            "finished_at": job.completed_at.isoformat().replace("+00:00", "Z"),
            "brief": {
                "pointers": "Why the eval failed",
                "notes": None,
                "reader": None,
                "length": "short",
                "voice": "Dry",
                "source_ids": None,
            },
            "error": None,
            "markdown": ARTICLE.strip(),
            "words": job.result["words"],
            "sources_used": 1,
            "sources_cut": False,
        },
    }
    assert job.result["words"] > 0


async def test_a_draft_that_stopped_on_an_error_is_the_last_one_with_its_sentence(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)
    await draft(check_runtime, writer, project, pointers="Why")
    clock.advance(minutes=2)
    drafter.script_failure(DRAFT, InjectableFailure.AUTHENTICATION)

    failed = await draft(check_runtime, writer, project, pointers="Why again", notes="n")

    last = state(writer, project)["last"]
    assert last["job_id"] == failed.id
    assert last["error"] == "The draft stopped: injected LLM failure: authentication."
    assert (last["markdown"], last["words"], last["sources_used"], last["sources_cut"]) == (
        None,
        0,
        0,
        False,
    )
    assert (last["brief"]["pointers"], last["brief"]["notes"]) == ("Why again", "n")


async def test_a_cancelled_draft_is_not_the_last_one(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)
    written = await draft(check_runtime, writer, project, pointers="Why")
    clock.advance(minutes=2)
    ask(writer, project, pointers="Why again")
    writer.delete(f"{article_path(project)}/draft")
    clock.advance(minutes=2)
    ask(writer, project, pointers="And again")
    with check_runtime.transaction() as session:
        queue = JobQueue(session)
        live = queue.active(f"draft:{article_id_of(project)}")
        assert live is not None
        queue.cancel(live)

    last = state(writer, project)["last"]

    assert last["job_id"] == written.id
    assert [job.status for job in jobs(check_runtime, article_id_of(project))] == [
        JobStatus.SUCCEEDED,
        JobStatus.CANCELLED,
        JobStatus.CANCELLED,
    ]


async def test_the_newest_finished_draft_is_the_last_one(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)
    say(drafter, ARTICLE.replace("failed", "broke"))
    await draft(check_runtime, writer, project, pointers="First")
    clock.advance(minutes=2)
    second = await draft(check_runtime, writer, project, pointers="Second")

    last = state(writer, project)["last"]

    assert (last["job_id"], last["brief"]["pointers"]) == (second.id, "Second")
    assert "broke" in last["markdown"]


async def test_a_draft_of_another_article_is_not_shown(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    sibling = create_article(writer, project)
    say(drafter)
    await draft(check_runtime, writer, project, article=sibling, pointers="Why")

    assert state(writer, project) == {"running_job_id": None, "last": None}


async def test_the_worker_has_nothing_to_do_for_a_cancelled_draft_and_the_state_stays_empty(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    ask(writer, project, pointers="Why")
    writer.delete(f"{article_path(project)}/draft")

    ran = await drafting_worker(check_runtime).run_until_idle()

    assert ran == ()
    assert state(writer, project) == {"running_job_id": None, "last": None}
