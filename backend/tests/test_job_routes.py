"""A user's jobs over HTTP: their state and their progress stream."""

from __future__ import annotations

import threading
import time

import pytest

from account_helpers import Browser, ClientResponse
from groundscribe.api.routes import jobs as job_routes
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.queue import JobQueue


def _finished_job(runtime: Runtime, user_id: str | None) -> str:
    with runtime.transaction() as session:
        queue = JobQueue(session)
        job = queue.enqueue(kind="check_claims", user_id=user_id)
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
        "article_id",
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


def test_an_open_stream_ends_when_its_session_is_revoked(
    admin: Browser, writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(job_routes, "SESSION_RECHECK_SECONDS", 0.0)
    writer_id = _writer_id(writer)
    with runtime.transaction() as session:
        job_id = JobQueue(session).enqueue(kind="check_claims", user_id=writer_id).id
    received: list[ClientResponse] = []
    stream = threading.Thread(
        target=lambda: received.append(writer.get(f"/jobs/{job_id}/events")), daemon=True
    )

    stream.start()
    time.sleep(0.3)  # long enough for the stream to open before the session ends
    assert admin.post(f"/admin/users/{writer_id}/disable").status_code == 200
    stream.join(timeout=10)

    assert not stream.is_alive()
    assert '"status": "pending"' in received[0].text
