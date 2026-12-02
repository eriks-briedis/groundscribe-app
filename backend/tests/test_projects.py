"""Projects over HTTP: create with a first article, list, rename, delete, and whose they are.

What a project's articles do (their titles, saves and revisions) is asserted on the article.
"""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from account_helpers import WRITER_TWO_PASSWORD, Browser, SteppedClock, enrol
from document_helpers import doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.document import validate
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.provenance.models import Operation
from project_helpers import (
    article_path,
    create_article,
    create_project,
    open_document,
    revisions,
    saved,
)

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
        "article_count",
        "source_count",
        "article",
    }
    assert set(project["article"]) == {
        "id",
        "project_id",
        "title",
        "title_is_custom",
        "created_at",
        "updated_at",
        "revision_ordinal",
        "word_count",
        "findings",
    }
    article = project["article"]
    assert (project["title"], project["article_count"], project["source_count"]) == (
        "Untitled",
        1,
        0,
    )
    assert article["project_id"] == project["id"]
    assert (
        article["title"],
        article["revision_ordinal"],
        article["word_count"],
        article["findings"],
    ) == ("Untitled", 1, 0, {"contradicted": 0, "unsupported": 0, "needs_rechecking": 0})
    opened = open_document(writer, project)
    (block,) = validate(opened["document"])["content"]
    assert block == {"type": "paragraph", "attrs": {"id": block["attrs"]["id"]}}
    assert (opened["revision"]["kind"], opened["revision"]["summary"]) == (
        "created",
        "Article created",
    )


def test_a_project_started_from_a_draft_keeps_it_and_takes_its_title(writer: Browser) -> None:
    project = create_project(writer, document=ARTICLE)

    assert (project["title"], project["article"]["title"], project["article"]["word_count"]) == (
        "Notes on a failed retrieval eval",
        "Notes on a failed retrieval eval",
        11,
    )
    assert open_document(writer, project)["document"] == ARTICLE


def test_a_project_can_be_given_its_own_title_from_the_start(writer: Browser) -> None:
    project = create_project(writer, title="  Eval write-up  ", document=ARTICLE)

    assert project["title"] == "Eval write-up"
    assert project["article"]["title"] == "Notes on a failed retrieval eval"


def test_a_draft_that_is_not_a_document_creates_nothing(writer: Browser, runtime: Runtime) -> None:
    response = writer.post("/projects", json={"document": doc({"type": "image"})})

    assert response.status_code == 422
    assert response.json() == {
        "detail": (
            "The article contains a kind of content the editor does not have, "
            "'image' (doc.content[0])."
        )
    }
    assert _count(runtime, Project) == 0
    assert _count(runtime, Article) == 0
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
    answer = saved(writer, older, ARTICLE, open_document(writer, older)["etag"])

    first, second = writer.get("/projects").json()
    assert (first["id"], second["id"]) == (older["id"], newer["id"])
    assert set(first) == {
        "id",
        "title",
        "created_at",
        "updated_at",
        "article_count",
        "source_count",
    }
    assert (first["article_count"], first["source_count"]) == (1, 0)
    assert (answer["article"]["revision_ordinal"], answer["article"]["word_count"]) == (2, 11)
    assert first["updated_at"] > first["created_at"]


def test_a_project_is_read_with_its_counts(writer: Browser) -> None:
    project = create_project(writer, title="Eval write-up")

    response = writer.get(f"/projects/{project['id']}")

    assert response.status_code == 200
    assert response.json() == {key: value for key, value in project.items() if key != "article"}


def test_a_user_with_no_projects_gets_an_empty_list(writer: Browser) -> None:
    assert writer.get("/projects").json() == []


@pytest.mark.usefixtures("sqlite_only")
def test_opening_a_document_does_not_wait_for_a_writer(writer: Browser, runtime: Runtime) -> None:
    """Opening only reads, so another connection's write lock does not hold it up."""
    project = create_project(writer)
    holder = sqlite3.connect(str(runtime.engine.url.database), isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    try:
        started = time.monotonic()
        response = writer.get(f"{article_path(project)}/document")
        elapsed = time.monotonic() - started
    finally:
        holder.execute("ROLLBACK")
        holder.close()

    assert response.status_code == 200
    assert elapsed < 5


# ---------------------------------------------------------------- titles


def test_the_title_follows_the_document_until_the_article_is_renamed(writer: Browser) -> None:
    project = create_project(writer)
    base = article_path(project)
    etag = open_document(writer, project)["etag"]

    etag = saved(writer, project, doc(heading(1, "First title")), etag)["etag"]
    assert open_document(writer, project)["article"]["title"] == "First title"

    renamed = writer.patch(base, json={"title": " My own name "})
    assert (renamed.status_code, renamed.json()["title"]) == (200, "My own name")

    saved(writer, project, doc(heading(1, "Second title")), etag)
    assert open_document(writer, project)["article"]["title"] == "My own name"


def _name(writer: Browser, project: dict[str, Any]) -> str:
    return str(writer.get(f"/projects/{project['id']}").json()["title"])


def test_the_project_is_named_for_its_first_article_until_it_is_renamed(writer: Browser) -> None:
    project = create_project(writer)
    etag = open_document(writer, project)["etag"]

    etag = saved(writer, project, doc(heading(1, "First title")), etag)["etag"]
    assert _name(writer, project) == "First title"
    assert writer.get("/projects").json()[0]["title"] == "First title"

    renamed = writer.patch(f"/projects/{project['id']}", json={"title": " My own name "})
    assert (renamed.status_code, renamed.json()["title"]) == (200, "My own name")
    assert open_document(writer, project)["article"]["title"] == "First title"
    saved(writer, project, doc(heading(1, "Second title")), etag, checkpoint=True)
    assert _name(writer, project) == "My own name"
    assert writer.get("/projects").json()[0]["title"] == "My own name"


def test_a_project_made_with_a_title_keeps_it_whatever_its_articles_are_called(
    writer: Browser,
) -> None:
    project = create_project(writer, title="Eval notes")
    etag = open_document(writer, project)["etag"]

    saved(writer, project, doc(heading(1, "A heading")), etag)

    assert _name(writer, project) == "Eval notes"
    assert open_document(writer, project)["article"]["title"] == "A heading"


def test_a_title_the_writer_gives_the_first_article_names_the_project_too(writer: Browser) -> None:
    project = create_project(writer)

    writer.patch(article_path(project), json={"title": "Chosen for the article"})

    assert _name(writer, project) == "Chosen for the article"


def test_the_title_of_another_article_does_not_name_the_project(
    writer: Browser, clock: SteppedClock
) -> None:
    project = create_project(writer, document=doc(heading(1, "First article")))
    clock.advance(minutes=1)

    second = create_article(writer, project, document=doc(heading(1, "Second article")))

    assert _name(writer, project) == "First article"
    etag = open_document(writer, project, second)["etag"]
    saved(writer, project, doc(heading(1, "Second, rewritten")), etag, article=second)
    assert _name(writer, project) == "First article"


def test_the_project_follows_the_oldest_article_left_when_the_first_is_deleted(
    writer: Browser, clock: SteppedClock
) -> None:
    project = create_project(writer, document=doc(heading(1, "First article")))
    clock.advance(minutes=1)
    create_article(writer, project, document=doc(heading(1, "Second article")))
    clock.advance(minutes=1)
    create_article(writer, project, document=doc(heading(1, "Third article")))

    assert writer.delete(article_path(project)).status_code == 204

    assert _name(writer, project) == "Second article"


def test_a_project_with_no_article_left_keeps_its_name(writer: Browser) -> None:
    project = create_project(writer, document=doc(heading(1, "Only article")))

    assert writer.delete(article_path(project)).status_code == 204

    assert _name(writer, project) == "Only article"


def test_a_project_the_writer_named_does_not_follow_the_article_left(writer: Browser) -> None:
    project = create_project(writer, document=doc(heading(1, "First article")))
    create_article(writer, project, document=doc(heading(1, "Second article")))
    writer.patch(f"/projects/{project['id']}", json={"title": "Mine"})

    assert writer.delete(article_path(project)).status_code == 204

    assert _name(writer, project) == "Mine"


def test_renaming_is_not_an_edit_of_the_article(writer: Browser, clock: SteppedClock) -> None:
    project = create_project(writer)
    clock.advance(minutes=5)

    renamed = writer.patch(f"/projects/{project['id']}", json={"title": "Renamed"}).json()

    assert renamed["updated_at"] == project["updated_at"]
    assert len(revisions(writer, project)) == 1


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
    etag = open_document(writer, doomed)["etag"]
    saved(writer, doomed, doc(paragraph(1, "A later draft.")), etag, checkpoint=True)
    me = writer.user()
    assert me is not None
    with runtime.transaction() as session:
        job_id = (
            JobQueue(session)
            .enqueue(
                kind="check_claims",
                user_id=me["id"],
                project_id=doomed["id"],
                article_id=doomed["article"]["id"],
            )
            .id
        )
    operation_id = (
        runtime.recorder()
        .start_operation(
            kind="check_claims",
            user_id=me["id"],
            project_id=doomed["id"],
            article_id=doomed["article"]["id"],
        )
        .id
    )

    response = writer.delete(f"/projects/{doomed['id']}")

    assert (response.status_code, response.content) == (204, b"")
    assert [project["id"] for project in writer.get("/projects").json()] == [kept["id"]]
    assert _count(runtime, Project) == 1
    assert _count(runtime, Article) == 1
    assert _count(runtime, Revision) == 1
    assert _count(runtime, ArtifactSnapshot) == 1
    with runtime.read_transaction() as session:
        job = session.get_one(Job, job_id)
        operation = session.get_one(Operation, operation_id)
        assert (job.project_id, job.article_id) == (None, None)
        assert (operation.project_id, operation.article_id) == (None, None)
    assert open_document(writer, kept)["revision"]["ordinal"] == 1


def test_deleting_a_project_cancels_its_jobs_waiting_and_running_and_keeps_those_of_others(
    writer: Browser, runtime: Runtime
) -> None:
    doomed = create_project(writer, document=ARTICLE)
    sibling = create_article(writer, doomed)
    kept = create_project(writer, title="Kept")
    me = writer.user()
    assert me is not None

    def enqueue(session: Session, kind: str, project: dict[str, Any], article: str | None) -> Job:
        return JobQueue(session).enqueue(
            kind=kind, user_id=me["id"], project_id=project["id"], article_id=article
        )

    with runtime.transaction() as session:
        running = enqueue(session, "review_article", doomed, doomed["article"]["id"]).id
        assert JobQueue(session).claim(worker_id="w1") is not None
        waiting = [
            enqueue(session, "check_claims", doomed, sibling["id"]).id,
            enqueue(session, "extract_source", doomed, None).id,
        ]
        untouched = enqueue(session, "check_claims", kept, kept["article"]["id"]).id

    assert writer.delete(f"/projects/{doomed['id']}").status_code == 204

    with runtime.read_transaction() as session:
        statuses = {
            job_id: session.get_one(Job, job_id).status for job_id in (running, *waiting, untouched)
        }
    assert statuses == {
        running: JobStatus.CANCELLED,
        waiting[0]: JobStatus.CANCELLED,
        waiting[1]: JobStatus.CANCELLED,
        untouched: JobStatus.PENDING,
    }


def test_a_deleted_project_is_gone_from_every_route(writer: Browser) -> None:
    project = create_project(writer)
    article = article_path(project)
    writer.delete(f"/projects/{project['id']}")

    for method, path in (
        ("GET", f"/projects/{project['id']}"),
        ("GET", f"/projects/{project['id']}/articles"),
        ("GET", f"{article}/document"),
        ("GET", f"{article}/revisions"),
        ("GET", f"{article}/revisions/1"),
        ("GET", f"{article}/revisions/1/diff"),
        ("DELETE", f"/projects/{project['id']}"),
    ):
        response = writer.request(method, path)
        assert (response.status_code, response.json()) == (404, {"detail": "No such project."})


# ---------------------------------------------------------------- whose they are


def test_another_user_cannot_change_or_delete_a_project(
    admin: Browser, writer: Browser, new_browser: Callable[..., Browser], runtime: Runtime
) -> None:
    project = create_project(writer, document=ARTICLE)
    etag = open_document(writer, project)["etag"]
    intruder = new_browser()
    enrol(admin, intruder, login="writer2", display_name="Writer Two", password=WRITER_TWO_PASSWORD)
    base = f"/projects/{project['id']}"
    article = article_path(project)
    mine = doc(paragraph(1, "Mine now."))

    attempts = [
        intruder.put(f"{article}/document", json={"document": mine, "base_etag": etag}),
        intruder.put(
            f"{article}/document", json={"document": mine, "base_etag": etag, "force": True}
        ),
        intruder.post(f"{article}/revisions/1/restore", json={"base_etag": etag, "force": True}),
        intruder.patch(f"{article}/revisions/1", json={"name": "Mine"}),
        intruder.patch(article, json={"title": "Mine"}),
        intruder.patch(base, json={"title": "Mine"}),
        intruder.get(f"{article}/revisions/1/diff"),
        intruder.delete(article),
        intruder.delete(base),
    ]

    assert [(a.status_code, a.json()) for a in attempts] == [
        (404, {"detail": "No such project."})
    ] * len(attempts)
    opened = open_document(writer, project)
    assert (opened["document"], opened["etag"]) == (ARTICLE, etag)
    assert opened["article"]["title"] == "Notes on a failed retrieval eval"
    assert writer.get(base).json()["title"] == "Notes on a failed retrieval eval"
    assert [r["name"] for r in revisions(writer, project)] == [None]
    assert _count(runtime, Project) == 1
    assert _count(runtime, Article) == 1


def test_project_routes_need_a_session(browser: Browser, writer: Browser) -> None:
    project = create_project(writer)

    assert browser.get("/projects").status_code == 401
    assert browser.post("/projects", json={}).status_code == 401
    assert browser.get(f"{article_path(project)}/document").status_code == 401
    assert browser.get(f"/projects/{project['id']}").status_code == 401
    assert browser.delete(f"/projects/{project['id']}").status_code == 401
    assert writer.get("/projects").json()[0]["id"] == project["id"]


# ---------------------------------------------------------------- the article after a save


def test_a_save_answers_with_the_article_whose_title_follows_the_first_heading(
    writer: Browser,
) -> None:
    project = create_project(writer)
    etag = open_document(writer, project)["etag"]

    answer = saved(writer, project, doc(heading(1, "First title")), etag)

    assert answer["article"] == open_document(writer, project)["article"]
    assert (answer["article"]["title"], answer["article"]["title_is_custom"]) == (
        "First title",
        False,
    )
    assert (answer["article"]["revision_ordinal"], answer["article"]["word_count"]) == (2, 2)

    again = saved(writer, project, doc(heading(1, "Second title")), answer["etag"])

    assert again["article"]["title"] == "Second title"


def test_after_a_rename_a_save_answers_with_the_persons_title(writer: Browser) -> None:
    project = create_project(writer)
    etag = open_document(writer, project)["etag"]
    renamed = writer.patch(article_path(project), json={"title": "My own name"})
    assert (renamed.json()["title"], renamed.json()["title_is_custom"]) == ("My own name", True)

    answer = saved(writer, project, doc(heading(1, "A heading")), etag)

    assert (answer["article"]["title"], answer["article"]["title_is_custom"]) == (
        "My own name",
        True,
    )


def test_a_restore_answers_with_the_article(writer: Browser) -> None:
    project = create_project(writer, document=ARTICLE)
    etag = open_document(writer, project)["etag"]
    saved(writer, project, doc(heading(1, "Another title")), etag, checkpoint=True)
    etag = open_document(writer, project)["etag"]

    restored = writer.post(
        f"{article_path(project)}/revisions/1/restore", json={"base_etag": etag}
    ).json()

    assert restored["article"] == open_document(writer, project)["article"]
    assert restored["article"]["title"] == "Notes on a failed retrieval eval"
    assert restored["article"]["revision_ordinal"] == 3


def test_an_article_says_whether_its_title_is_the_persons_own(writer: Browser) -> None:
    """A project's name is its own: giving one does not stop the article following its text."""
    project = create_project(writer, title="Eval write-up")
    plain = create_project(writer)
    assert (project["article"]["title_is_custom"], plain["article"]["title_is_custom"]) == (
        False,
        False,
    )

    renamed = writer.patch(article_path(project), json={"title": "Eval notes"})

    assert renamed.json()["title_is_custom"] is True
    assert open_document(writer, project)["article"]["title_is_custom"] is True
    assert open_document(writer, plain)["article"]["title_is_custom"] is False
    assert writer.get(f"/projects/{project['id']}").json()["title"] == "Eval write-up"
