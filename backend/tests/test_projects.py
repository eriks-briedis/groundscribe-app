"""Projects over HTTP: create, list, rename, delete, and whose they are."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from sqlalchemy import func, select

from account_helpers import WRITER_TWO_PASSWORD, Browser, SteppedClock, enrol
from document_helpers import doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.document import validate
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Project, Revision
from groundscribe.provenance.models import Operation
from project_helpers import create_project, open_document, revisions, saved

ARTICLE = doc(heading(1, "Notes on a failed retrieval eval"), paragraph(2, "6 of 10 tests passed."))


def _count(runtime: Runtime, model: type) -> int:
    with runtime.read_transaction() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


# ---------------------------------------------------------------- creating


def test_a_project_started_from_nothing_is_one_empty_paragraph_called_untitled(
    writer: Browser,
) -> None:
    project = create_project(writer)

    assert set(project) == {
        "id",
        "title",
        "created_at",
        "updated_at",
        "last_opened_at",
        "revision_ordinal",
        "word_count",
        "source_count",
    }
    assert (
        project["title"],
        project["revision_ordinal"],
        project["word_count"],
        project["source_count"],
    ) == ("Untitled", 1, 0, 0)
    opened = open_document(writer, project["id"])
    (block,) = validate(opened["document"])["content"]
    assert block == {"type": "paragraph", "attrs": {"id": block["attrs"]["id"]}}
    assert (opened["revision"]["kind"], opened["revision"]["summary"]) == (
        "created",
        "Project created",
    )


def test_a_project_started_from_a_draft_keeps_it_and_takes_its_title(writer: Browser) -> None:
    project = create_project(writer, document=ARTICLE)

    assert (project["title"], project["word_count"]) == ("Notes on a failed retrieval eval", 11)
    assert open_document(writer, project["id"])["document"] == ARTICLE


def test_a_project_can_be_given_its_own_title_from_the_start(writer: Browser) -> None:
    project = create_project(writer, title="  Eval write-up  ", document=ARTICLE)

    assert project["title"] == "Eval write-up"


def test_a_draft_that_is_not_a_document_creates_nothing(writer: Browser, runtime: Runtime) -> None:
    response = writer.post("/projects", json={"document": doc({"type": "table"})})

    assert response.status_code == 422
    assert response.json() == {"detail": "doc.content[0]: unknown node type 'table'."}
    assert _count(runtime, Project) == 0
    assert _count(runtime, ArtifactSnapshot) == 0


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_a_title_is_one_to_two_hundred_characters(writer: Browser, title: str) -> None:
    response = writer.post("/projects", json={"title": title})

    assert response.status_code == 422
    assert response.json() == {
        "detail": "The title must be 1 to 200 characters long.",
        "field": "title",
    }
    assert writer.get("/projects").json() == []


# ---------------------------------------------------------------- listing


def test_the_list_holds_the_users_own_projects_most_recently_edited_first(
    admin: Browser, writer: Browser, clock: SteppedClock
) -> None:
    older = create_project(writer, title="Older")
    clock.advance(minutes=1)
    newer = create_project(writer, title="Newer")
    create_project(admin, title="Somebody else's")

    assert [project["title"] for project in writer.get("/projects").json()] == ["Newer", "Older"]

    clock.advance(minutes=1)
    saved(writer, older["id"], ARTICLE, open_document(writer, older["id"])["etag"])

    first, second = writer.get("/projects").json()
    assert (first["id"], second["id"]) == (older["id"], newer["id"])
    assert (first["revision_ordinal"], first["word_count"]) == (2, 11)
    assert first["updated_at"] > first["created_at"]


def test_a_user_with_no_projects_gets_an_empty_list(writer: Browser) -> None:
    assert writer.get("/projects").json() == []


def test_opening_a_document_records_when(writer: Browser, clock: SteppedClock) -> None:
    project = create_project(writer)
    clock.advance(hours=2)

    opened = open_document(writer, project["id"])["project"]

    assert opened["last_opened_at"] > project["last_opened_at"]
    assert opened["updated_at"] == project["updated_at"]
    (listed,) = writer.get("/projects").json()
    assert listed["last_opened_at"] == opened["last_opened_at"]


# ---------------------------------------------------------------- titles


def test_the_title_follows_the_document_until_the_project_is_renamed(writer: Browser) -> None:
    project = create_project(writer)
    etag = open_document(writer, project["id"])["etag"]

    etag = saved(writer, project["id"], doc(heading(1, "First title")), etag)["etag"]
    assert open_document(writer, project["id"])["project"]["title"] == "First title"

    renamed = writer.patch(f"/projects/{project['id']}", json={"title": " My own name "})
    assert (renamed.status_code, renamed.json()["title"]) == (200, "My own name")

    saved(writer, project["id"], doc(heading(1, "Second title")), etag)
    assert open_document(writer, project["id"])["project"]["title"] == "My own name"


def test_renaming_is_not_an_edit_of_the_article(writer: Browser, clock: SteppedClock) -> None:
    project = create_project(writer)
    clock.advance(minutes=5)

    renamed = writer.patch(f"/projects/{project['id']}", json={"title": "Renamed"}).json()

    assert renamed["updated_at"] == project["updated_at"]
    assert len(revisions(writer, project["id"])) == 1


@pytest.mark.parametrize("body", [{}, {"title": ""}, {"title": "x" * 201}, {"title": None}])
def test_a_rename_needs_a_usable_title(writer: Browser, body: dict[str, object]) -> None:
    project = create_project(writer, title="Kept")

    assert writer.patch(f"/projects/{project['id']}", json=body).status_code == 422
    assert writer.get("/projects").json()[0]["title"] == "Kept"


# ---------------------------------------------------------------- deleting


def test_deleting_a_project_removes_its_revisions_and_releases_what_named_it(
    writer: Browser, runtime: Runtime
) -> None:
    doomed = create_project(writer, document=ARTICLE)
    kept = create_project(writer, title="Kept")
    etag = open_document(writer, doomed["id"])["etag"]
    saved(writer, doomed["id"], doc(paragraph(1, "A later draft.")), etag, checkpoint=True)
    me = writer.user()
    assert me is not None
    with runtime.transaction() as session:
        job_id = (
            JobQueue(session)
            .enqueue(kind="check_claims", user_id=me["id"], project_id=doomed["id"])
            .id
        )
    operation_id = (
        runtime.recorder()
        .start_operation(kind="check_claims", user_id=me["id"], project_id=doomed["id"])
        .id
    )

    response = writer.delete(f"/projects/{doomed['id']}")

    assert (response.status_code, response.content) == (204, b"")
    assert [project["id"] for project in writer.get("/projects").json()] == [kept["id"]]
    assert _count(runtime, Project) == 1
    assert _count(runtime, Revision) == 1
    assert _count(runtime, ArtifactSnapshot) == 1
    with runtime.read_transaction() as session:
        assert session.get_one(Job, job_id).project_id is None
        assert session.get_one(Operation, operation_id).project_id is None
    assert open_document(writer, kept["id"])["revision"]["ordinal"] == 1


def test_a_deleted_project_is_gone_from_every_route(writer: Browser) -> None:
    project = create_project(writer)
    writer.delete(f"/projects/{project['id']}")

    for method, path in (
        ("GET", "/document"),
        ("GET", "/revisions"),
        ("GET", "/revisions/1"),
        ("GET", "/revisions/1/diff"),
        ("DELETE", ""),
    ):
        response = writer.request(method, f"/projects/{project['id']}{path}")
        assert (response.status_code, response.json()) == (404, {"detail": "No such project."})


# ---------------------------------------------------------------- whose they are


def test_another_user_cannot_change_or_delete_a_project(
    admin: Browser, writer: Browser, new_browser: Callable[..., Browser], runtime: Runtime
) -> None:
    project = create_project(writer, document=ARTICLE)
    etag = open_document(writer, project["id"])["etag"]
    intruder = new_browser()
    enrol(admin, intruder, login="writer2", display_name="Writer Two", password=WRITER_TWO_PASSWORD)
    base = f"/projects/{project['id']}"
    mine = doc(paragraph(1, "Mine now."))

    attempts = [
        intruder.put(f"{base}/document", json={"document": mine, "base_etag": etag}),
        intruder.put(f"{base}/document", json={"document": mine, "base_etag": etag, "force": True}),
        intruder.post(f"{base}/revisions/1/restore", json={"base_etag": etag, "force": True}),
        intruder.patch(f"{base}/revisions/1", json={"name": "Mine"}),
        intruder.patch(base, json={"title": "Mine"}),
        intruder.get(f"{base}/revisions/1/diff"),
        intruder.delete(base),
    ]

    assert [(a.status_code, a.json()) for a in attempts] == [
        (404, {"detail": "No such project."})
    ] * len(attempts)
    opened = open_document(writer, project["id"])
    assert (opened["document"], opened["etag"]) == (ARTICLE, etag)
    assert opened["project"]["title"] == "Notes on a failed retrieval eval"
    assert [r["name"] for r in revisions(writer, project["id"])] == [None]
    assert _count(runtime, Project) == 1


def test_project_routes_need_a_session(browser: Browser, writer: Browser) -> None:
    project = create_project(writer)

    assert browser.get("/projects").status_code == 401
    assert browser.post("/projects", json={}).status_code == 401
    assert browser.get(f"/projects/{project['id']}/document").status_code == 401
    assert browser.delete(f"/projects/{project['id']}").status_code == 401
    assert writer.get("/projects").json()[0]["id"] == project["id"]
