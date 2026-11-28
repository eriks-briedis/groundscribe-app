"""A user's jobs over HTTP: their state and their progress stream."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from account_helpers import Browser, enrol
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.queue import JobQueue


@pytest.fixture
def writer(admin: Browser, new_browser: Callable[..., Browser]) -> Browser:
    browser = new_browser()
    enrol(admin, browser)
    return browser


def _finished_job(runtime: Runtime, user_id: str | None) -> str:
    with runtime.transaction() as session:
        queue = JobQueue(session)
        job = queue.enqueue(kind="check_claims", user_id=user_id, project_id="project-1")
        queue.claim(worker_id="w1")
        queue.append_event(job.id, "progress", {"done": 1, "of": 2})
        queue.append_event(job.id, "progress", {"done": 2, "of": 2})
        queue.complete(job.id, worker_id="w1", result={"checked": 2})
        return job.id


def _writer_id(writer: Browser) -> str:
    me = writer.user()
    assert me is not None
    return str(me["id"])


def test_the_owner_reads_their_job_without_its_internals(writer: Browser, runtime: Runtime) -> None:
    job_id = _finished_job(runtime, _writer_id(writer))

    response = writer.get(f"/jobs/{job_id}")

    assert response.status_code == 200
    job = response.json()
    assert set(job) == {
        "id",
        "kind",
        "status",
        "project_id",
        "result",
        "error_type",
        "error_message",
        "created_at",
        "completed_at",
    }
    assert (job["id"], job["kind"], job["status"]) == (job_id, "check_claims", "succeeded")
    assert job["result"] == {"checked": 2}


def test_the_owner_streams_their_jobs_events_until_it_ends(
    writer: Browser, runtime: Runtime
) -> None:
    job_id = _finished_job(runtime, _writer_id(writer))

    response = writer.get(f"/jobs/{job_id}/events")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = [line for line in response.text.splitlines() if line.startswith("event: ")]
    assert events == [
        "event: job.status",
        "event: progress",
        "event: progress",
        "event: job.status",
    ]
    assert '"status": "succeeded"' in response.text


def test_a_reconnecting_stream_resumes_after_the_last_event_seen(
    writer: Browser, runtime: Runtime
) -> None:
    job_id = _finished_job(runtime, _writer_id(writer))

    response = writer.get(f"/jobs/{job_id}/events", headers={"Last-Event-ID": "0"})

    assert [line for line in response.text.splitlines() if line.startswith("id: ")] == ["id: 1"]


def test_a_job_nobody_owns_is_not_found_for_everyone(
    admin: Browser, writer: Browser, runtime: Runtime
) -> None:
    job_id = _finished_job(runtime, None)

    for browser in (admin, writer):
        for path in (f"/jobs/{job_id}", f"/jobs/{job_id}/events"):
            response = browser.get(path)
            assert (response.status_code, response.json()) == (404, {"detail": "No such job."})


def test_job_routes_need_a_session(browser: Browser, runtime: Runtime) -> None:
    job_id = _finished_job(runtime, None)

    assert browser.get(f"/jobs/{job_id}").status_code == 401
    assert browser.get(f"/jobs/{job_id}/events").status_code == 401
