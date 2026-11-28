"""Ownership: nobody reaches another user's rows by changing an identifier."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from sqlalchemy.orm import Session

from account_helpers import WRITER_TWO_PASSWORD, Browser, add_user, enrol
from groundscribe.accounts.errors import NotFound
from groundscribe.accounts.ownership import load_owned
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from ownership_harness import (
    BODIES,
    EXEMPT_ROUTES,
    FILES,
    LISTING_ROUTES,
    OWNED_ROUTES,
    OWNER_STATUS,
    QUERIES,
    assert_cannot_reach,
    send,
)
from project_helpers import create_project, open_document
from source_helpers import read_sources, source, sources, uploaded


@pytest.fixture
def writers_rows(writer: Browser, runtime: Runtime) -> dict[str, str]:
    """One row of each owned kind, belonging to the writer."""
    me = writer.user()
    assert me is not None
    with runtime.transaction() as session:
        queue = JobQueue(session)
        job = queue.enqueue(kind="check_claims", user_id=me["id"])
        queue.claim(worker_id="w1")
        queue.complete(job.id, worker_id="w1", result={"checked": 2})
    (own_session,) = writer.get("/auth/sessions").json()
    project = create_project(writer, title="The writer's article")
    notes = uploaded(writer, project["id"], "eval-run-notes.md", b"6 of 10 tests passed.")
    read_sources(runtime)
    return {
        "job_id": job.id,
        "session_id": own_session["id"],
        "project_id": project["id"],
        "source_id": notes["id"],
    }


def test_a_second_user_cannot_reach_anything_of_the_first(
    admin: Browser,
    writer: Browser,
    writers_rows: dict[str, str],
    new_browser: Callable[..., Browser],
) -> None:
    intruder = new_browser()
    enrol(admin, intruder, login="writer2", display_name="Writer Two", password=WRITER_TWO_PASSWORD)

    assert_cannot_reach(intruder, writers_rows)

    assert writer.get(f"/jobs/{writers_rows['job_id']}").status_code == 200
    assert writer.user() is not None
    _assert_project_untouched(writer, writers_rows["project_id"])
    _assert_source_untouched(writer, writers_rows)


def test_an_administrator_cannot_reach_a_users_rows_either(
    admin: Browser, writer: Browser, writers_rows: dict[str, str]
) -> None:
    assert_cannot_reach(admin, writers_rows)

    assert writer.user() is not None
    _assert_project_untouched(writer, writers_rows["project_id"])
    _assert_source_untouched(writer, writers_rows)


def _assert_project_untouched(writer: Browser, project_id: str) -> None:
    """Neither saved over, restored, renamed nor deleted by the walk."""
    opened = open_document(writer, project_id)
    assert opened["project"]["title"] == "The writer's article"
    assert (opened["revision"]["ordinal"], opened["revision"]["name"]) == (1, None)


def _assert_source_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither added to, renamed, replaced nor deleted by the walk."""
    (listed,) = sources(writer, rows["project_id"])
    detail = source(writer, rows["project_id"], rows["source_id"])
    assert (listed["name"], listed["role"], len(detail["revisions"])) == (
        "eval-run-notes.md",
        "source",
        1,
    )


def test_the_owner_reaches_every_row_the_harness_denies_to_others(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    """Otherwise the harness would pass against routes that answer 404 to everyone."""
    for method, template in OWNED_ROUTES:
        response = send(writer, method, template, writers_rows)
        expected = OWNER_STATUS.get((method, template))
        assert response.status_code in ((expected,) if expected else (200, 204)), (
            f"{method} {template} answered {response.status_code}"
        )


def test_every_route_with_a_path_parameter_is_covered_or_exempt_with_a_reason(
    app: FastAPI,
) -> None:
    parametrised = {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if route.path is not None and "{" in route.path
        for method in route.methods or ()
    }

    assert set(OWNED_ROUTES).isdisjoint(EXEMPT_ROUTES)
    assert set(BODIES) | set(QUERIES) | set(FILES) | set(OWNER_STATUS) <= set(OWNED_ROUTES)
    assert parametrised == set(OWNED_ROUTES) | set(EXEMPT_ROUTES)
    assert all(reason.strip() for reason in EXEMPT_ROUTES.values())


def test_every_listing_route_in_the_harness_exists(app: FastAPI) -> None:
    paths = {route.path for route in iter_route_contexts(app.routes)}

    assert set(LISTING_ROUTES) <= paths


def test_a_row_is_loaded_for_its_owner_and_not_found_for_anyone_else(db_session: Session) -> None:
    owner = add_user(db_session, "writer")
    other = add_user(db_session, "writer2")
    queue = JobQueue(db_session)
    job = queue.enqueue(kind="check_claims", user_id=owner.id)
    system_job = queue.enqueue(kind="housekeeping")

    assert load_owned(db_session, Job, job.id, owner=owner, what="job") is job
    for row_id in (job.id, system_job.id, "no-such-job"):
        with pytest.raises(NotFound, match="No such job"):
            load_owned(db_session, Job, row_id, owner=other, what="job")
