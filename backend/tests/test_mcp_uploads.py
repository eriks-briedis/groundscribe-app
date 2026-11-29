"""Files sent ahead of a preview, and how much one user may have staged."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock
from groundscribe.app.runtime import Runtime
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.importing.errors import StagingFull
from groundscribe.importing.limits import UPLOAD_LIFETIME
from groundscribe.importing.models import StagedUpload
from groundscribe.mcp_server.server import CALL_TOO_LARGE
from groundscribe.sources.limits import MAX_UPLOAD_BYTES
from mcp_helpers import Agent
from source_helpers import docx, pdf, read_sources

REPORT = "Suite,Passed\nretrieval-v2,6\n"


def _project(agent: Agent) -> str:
    return str(agent.call("create_project", title="Article").data["id"])


def _commit(agent: Agent, project_id: str, *items: dict[str, Any]) -> dict[str, Any]:
    previewed = agent.call("preview_source_import", project_id=project_id, sources=list(items))
    assert not previewed.is_error, previewed.text
    committed = agent.call("commit_source_import", import_id=previewed.data["import_id"])
    assert not committed.is_error, committed.text
    return committed.data


def test_an_upload_answers_with_the_id_the_size_and_the_hash_and_when_it_goes(
    agent: Agent, clock: SteppedClock
) -> None:
    data = REPORT.encode()

    response = agent.upload("results.csv", data)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"upload_id", "file_name", "size_bytes", "content_hash", "expires_at"}
    assert (body["file_name"], body["size_bytes"]) == ("results.csv", len(data))
    assert body["content_hash"] == hashlib.sha256(data).hexdigest()
    assert body["expires_at"] == (clock() + UPLOAD_LIFETIME).isoformat().replace("+00:00", "Z")
    assert response.headers["cache-control"] == "no-store"


def test_an_uploaded_file_is_imported_byte_for_byte_under_the_title_it_is_given(
    agent: Agent, writer: Browser, runtime: Runtime
) -> None:
    project = _project(agent)
    report = pdf("The run failed 4 of 10 tests.")
    upload_id = agent.upload("../../reports/run 7.pdf", report).json()["upload_id"]

    committed = _commit(
        agent,
        project,
        {"title": "Run 7 report", "upload_id": upload_id, "origin": "reports/run-7.pdf"},
    )
    read_sources(runtime)

    source_id = committed["items"][0]["source_id"]
    found = writer.get(f"/projects/{project}/sources/{source_id}").json()
    assert (found["name"], found["media_type"], found["revision"]["status"]) == (
        "Run 7 report",
        "application/pdf",
        "ready",
    )
    assert found["revision"]["content_hash"] == hashlib.sha256(report).hexdigest()
    original = writer.get(f"/projects/{project}/sources/{source_id}/revisions/1/original")
    assert original.content == report
    assert "run%207.pdf" in original.headers["content-disposition"]
    assert "reports" not in original.headers["content-disposition"]


def test_a_word_file_is_imported_as_an_upload(agent: Agent, runtime: Runtime) -> None:
    project = _project(agent)
    upload_id = agent.upload("notes.docx", docx(lambda d: d.add_paragraph("Six passed."))).json()[
        "upload_id"
    ]

    committed = _commit(agent, project, {"title": "Notes", "upload_id": upload_id})
    read_sources(runtime)

    (listed,) = agent.call("list_sources", project_id=project).data["sources"]
    assert committed["items"][0]["result"] == "added"
    assert (listed["format"], listed["status"]) == ("docx", "ready")


def test_the_preview_reports_the_uploaded_files_format_size_and_hash(agent: Agent) -> None:
    project = _project(agent)
    data = REPORT.encode()
    upload_id = agent.upload("results.csv", data).json()["upload_id"]

    previewed = agent.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Results", "upload_id": upload_id}],
    )

    (item,) = previewed.data["items"]
    assert (item["action"], item["format"], item["size_bytes"]) == ("add", "csv", len(data))
    assert item["content_hash"] == hashlib.sha256(data).hexdigest()


def test_one_upload_can_be_named_by_two_previews_and_by_two_items_of_a_different_origin(
    agent: Agent,
) -> None:
    project = _project(agent)
    upload_id = agent.upload("results.csv", REPORT.encode()).json()["upload_id"]

    first = _commit(agent, project, {"title": "Results", "upload_id": upload_id, "origin": "a.csv"})
    second = _commit(agent, project, {"title": "Again", "upload_id": upload_id, "origin": "b.csv"})

    assert [first["items"][0]["result"], second["items"][0]["result"]] == ["added", "added"]


def test_a_file_that_is_not_a_kind_the_application_reads_is_refused_at_the_door(
    agent: Agent,
) -> None:
    refused = agent.upload("photo.png", b"\x89PNG\r\n")

    assert refused.status_code == 422
    assert refused.json()["field"] == "file"
    assert refused.json()["detail"].startswith(
        "Only files that can be read as text can be imported:"
    )
    assert ".pdf" in refused.json()["detail"] and ".png" not in refused.json()["detail"]


def test_an_empty_file_is_refused(agent: Agent) -> None:
    refused = agent.upload("notes.md", b"")

    assert refused.status_code == 422
    assert refused.json() == {"detail": "The file is empty.", "field": "file"}


def test_a_file_over_twenty_five_megabytes_is_refused_before_it_is_kept(
    agent: Agent, runtime: Runtime
) -> None:
    refused = agent.upload("big.txt", b"x" * (MAX_UPLOAD_BYTES + 1))

    assert refused.status_code == 413
    assert refused.json() == {"detail": "Files up to 25 MB can be added."}
    with runtime.read_transaction() as session:
        assert session.scalar(select(func.count()).select_from(StagedUpload)) == 0


def test_a_file_of_exactly_the_limit_is_kept(agent: Agent) -> None:
    assert agent.upload("big.txt", b"x" * MAX_UPLOAD_BYTES).status_code == 201


def test_an_upload_needs_the_file_part(agent: Agent) -> None:
    response = agent.post("/mcp/uploads", data={"name": "notes.md"})

    assert response.status_code == 422


def test_the_upload_needs_a_key_and_not_a_session(
    writer: Browser, serving_browser: Browser
) -> None:
    anonymous = serving_browser.http.post("/mcp/uploads", files={"file": ("a.md", b"text")})

    assert anonymous.status_code == 401
    assert writer.post("/mcp/uploads", files={"file": ("a.md", b"text")}).status_code == 401


def test_another_users_upload_is_not_found_by_its_id(agent: Agent, agent2: Agent) -> None:
    upload_id = agent.upload("results.csv", REPORT.encode()).json()["upload_id"]
    project = _project(agent2)

    previewed = agent2.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Stolen", "upload_id": upload_id}],
    )

    (item,) = previewed.data["items"]
    assert item["action"] == "rejected"
    assert item["reason"].startswith("No upload with that upload_id exists.")


def test_an_upload_waits_a_day_and_then_is_gone(agent: Agent, clock: SteppedClock) -> None:
    project = _project(agent)
    upload_id = agent.upload("results.csv", REPORT.encode()).json()["upload_id"]
    item = {"title": "Results", "upload_id": upload_id}

    clock.advance(hours=23, minutes=59)
    still = agent.call("preview_source_import", project_id=project, sources=[item])
    clock.advance(minutes=2)
    gone = agent.call("preview_source_import", project_id=project, sources=[item])

    assert still.data["items"][0]["action"] == "add"
    assert gone.data["items"][0]["action"] == "rejected"


def test_a_preview_made_from_an_upload_can_be_committed_after_the_upload_expired(
    agent: Agent, clock: SteppedClock
) -> None:
    project = _project(agent)
    upload_id = agent.upload("results.csv", REPORT.encode()).json()["upload_id"]
    clock.advance(hours=23, minutes=30)
    previewed = agent.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Results", "upload_id": upload_id}],
    )
    clock.advance(minutes=45)

    committed = agent.call("commit_source_import", import_id=previewed.data["import_id"])

    assert committed.is_error is False
    assert committed.data["items"][0]["result"] == "added"


def test_expired_uploads_are_removed_when_anybody_stages_something_again(
    agent: Agent, agent2: Agent, runtime: Runtime, clock: SteppedClock
) -> None:
    agent.upload("results.csv", REPORT.encode())
    clock.advance(hours=25)

    agent2.upload("other.csv", REPORT.encode())

    with runtime.read_transaction() as session:
        assert session.scalar(select(func.count()).select_from(StagedUpload)) == 1
        assert (
            session.scalar(
                select(func.count())
                .select_from(ArtifactSnapshot)
                .where(ArtifactSnapshot.artifact_type == "staged_import")
            )
            == 1
        )


# ---------------------------------------------------------------- how much one user may stage


@pytest.fixture
def small_share(monkeypatch: pytest.MonkeyPatch) -> int:
    """A share of 100 bytes, so that the limit is reached without staging 200 MB."""
    monkeypatch.setattr("groundscribe.importing.staging.MAX_STAGED_BYTES", 100)
    return 100


def test_what_one_user_has_staged_is_capped_and_the_sentence_says_what_to_do(
    agent: Agent, small_share: int
) -> None:
    assert agent.upload("a.txt", b"x" * 60).status_code == 201

    refused = agent.upload("b.txt", b"x" * 60)

    assert refused.status_code == 409
    assert refused.json() == {"detail": str(StagingFull())}
    assert agent.upload("c.txt", b"x" * 40).status_code == 201


def test_the_cap_counts_the_text_of_previews_and_a_commit_frees_it(
    agent: Agent, small_share: int
) -> None:
    project = _project(agent)
    previewed = agent.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "Notes", "content": "w" * 80}],
    )
    assert previewed.is_error is False

    refused_upload = agent.upload("a.txt", b"x" * 30)
    refused_preview = agent.call(
        "preview_source_import",
        project_id=project,
        sources=[{"title": "More", "content": "w" * 30}],
    )
    agent.call("commit_source_import", import_id=previewed.data["import_id"])

    assert refused_upload.status_code == 409
    assert refused_preview.is_error is True
    assert str(StagingFull()) in refused_preview.text
    assert agent.upload("a.txt", b"x" * 30).status_code == 201


def test_one_users_share_does_not_use_up_anothers(
    agent: Agent, agent2: Agent, small_share: int
) -> None:
    assert agent.upload("a.txt", b"x" * 90).status_code == 201

    assert agent2.upload("a.txt", b"x" * 90).status_code == 201
    assert agent.upload("b.txt", b"x" * 20).status_code == 409


def test_an_upload_named_by_a_preview_is_not_counted_twice(agent: Agent, small_share: int) -> None:
    project = _project(agent)
    upload_id = agent.upload("a.txt", b"x" * 80).json()["upload_id"]

    for number in range(3):
        previewed = agent.call(
            "preview_source_import",
            project_id=project,
            sources=[{"title": f"Notes {number}", "upload_id": upload_id}],
        )
        assert previewed.is_error is False, previewed.text


# ---------------------------------------------------------------- how large a call may be


def test_a_call_may_carry_more_than_the_general_limit_of_the_api(agent: Agent) -> None:
    project = _project(agent)
    text = "A sentence of the source. " * 76_000
    assert 1_900_000 < len(text) < 2_000_000

    previewed = agent.call(
        "preview_source_import",
        project_id=project,
        sources=[
            {"title": "One", "content": text, "origin": "one.md"},
            {"title": "Two", "content": text, "origin": "two.md"},
        ],
    )

    assert previewed.is_error is False
    assert [item["action"] for item in previewed.data["items"]] == ["add", "add"]


def test_a_call_over_sixteen_megabytes_is_refused_with_where_to_send_files_instead(
    agent: Agent,
) -> None:
    refused = agent.post(
        "/mcp",
        content=b" " * (16 * 1024 * 1024 + 1),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )

    assert refused.status_code == 413
    assert refused.json() == {"detail": CALL_TOO_LARGE}
    assert "POST /mcp/uploads" in refused.json()["detail"]


def test_a_body_sent_in_chunks_is_refused_as_json_too_when_it_goes_over_the_limit(
    agent: Agent,
) -> None:
    def pieces() -> Iterator[bytes]:
        for _ in range(17):
            yield b" " * (1024 * 1024)

    refused = agent.post(
        "/mcp",
        content=pieces(),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )

    assert refused.status_code == 413
    assert refused.headers["content-type"] == "application/json"
    assert refused.json() == {"detail": CALL_TOO_LARGE}
