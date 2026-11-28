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
    LISTING_ROUTES,
    OWNED_ROUTES,
    POSITIONS,
    assert_cannot_reach,
)
from project_helpers import create_project, open_document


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
    return {"job_id": job.id, "session_id": own_session["id"], "project_id": project["id"]}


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


def test_an_administrator_cannot_reach_a_users_rows_either(
    admin: Browser, writer: Browser, writers_rows: dict[str, str]
) -> None:
    assert_cannot_reach(admin, writers_rows)

    assert writer.user() is not None
    _assert_project_untouched(writer, writers_rows["project_id"])


def _assert_project_untouched(writer: Browser, project_id: str) -> None:
    """Neither saved over, restored, renamed nor deleted by the walk."""
    opened = open_document(writer, project_id)
    assert opened["project"]["title"] == "The writer's article"
    assert (opened["revision"]["ordinal"], opened["revision"]["name"]) == (1, None)


def test_the_owner_reaches_every_row_the_harness_denies_to_others(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    """Otherwise the harness would pass against routes that answer 404 to everyone."""
    for method, template in OWNED_ROUTES:
        path = template.format(**POSITIONS, **writers_rows)
        response = writer.request(method, path, json=BODIES.get((method, template)))
        assert response.status_code in (200, 204), f"{method} {template}"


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
    assert set(BODIES) <= set(OWNED_ROUTES)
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
