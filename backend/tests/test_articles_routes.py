"""The articles of a project over HTTP: make, list, rename, copy, delete, and whose they are."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import ColumnElement, event, func, select

from account_helpers import Browser, SteppedClock
from claim_helpers import CLAIM, passage, two_claims
from claim_helpers import NOTES as SOURCE_NOTES
from document_helpers import (
    claim,
    claimed,
    comment,
    doc,
    heading,
    origin_of,
    paragraph,
    table,
    text,
)
from groundscribe.app.runtime import Runtime
from groundscribe.claims.models import Claim, ClaimEvent, ClaimEvidence
from groundscribe.comments.enums import CommentScope, ProposalStatus
from groundscribe.comments.models import Comment, EditProposal, EditProposalComment
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.provenance.models import Operation
from groundscribe.reviewing.enums import NoteStatus, NoteWeight, ReviewNoteKind
from groundscribe.reviewing.models import Review, ReviewNote
from project_helpers import (
    article_path,
    create_article,
    create_project,
    open_document,
    revisions,
    saved,
)
from source_helpers import read_sources, source, uploaded
from trace_helpers import trace, user_id

NOTES = doc(heading(1, "Notes on a failed retrieval eval"), paragraph(2, "6 of 10 tests passed."))
COMMENT_ID = "00000000-0000-4000-8000-000000000001"


def _articles(writer: Browser, project: dict[str, object]) -> list[dict[str, object]]:
    response = writer.get(f"/projects/{project['id']}/articles")
    assert response.status_code == 200, response.text
    return list(response.json()["articles"])


def _count(runtime: Runtime, model: type, *conditions: ColumnElement[bool]) -> int:
    with runtime.read_transaction() as session:
        return session.execute(
            select(func.count()).select_from(model).where(*conditions)
        ).scalar_one()


# ---------------------------------------------------------------- making and listing


def test_a_project_is_made_with_its_first_article_and_can_hold_more(writer: Browser) -> None:
    project = create_project(writer, title="Retrieval evals", document=NOTES)

    first = project["article"]
    assert (project["title"], project["article_count"]) == ("Retrieval evals", 1)
    assert set(first) == {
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
    assert (first["project_id"], first["title"], first["title_is_custom"]) == (
        project["id"],
        "Notes on a failed retrieval eval",
        False,
    )
    second = create_article(writer, project)
    assert second["id"] != first["id"]
    assert writer.get(f"/projects/{project['id']}").json()["article_count"] == 2
    assert [item["article_count"] for item in writer.get("/projects").json()] == [2]


def test_an_article_is_made_empty_or_with_a_title_or_from_a_document(writer: Browser) -> None:
    project = create_project(writer)

    empty = create_article(writer, project)
    named = create_article(writer, project, title="  Second article ")
    written = create_article(writer, project, document=NOTES)

    assert (empty["title"], empty["title_is_custom"], empty["word_count"]) == ("Untitled", False, 0)
    assert (named["title"], named["title_is_custom"]) == ("Second article", True)
    assert (written["title"], written["word_count"], written["revision_ordinal"]) == (
        "Notes on a failed retrieval eval",
        11,
        1,
    )
    opened = open_document(writer, project, written)
    assert opened["document"]["content"][1]["content"][0]["text"] == "6 of 10 tests passed."
    assert (opened["revision"]["kind"], opened["revision"]["ordinal"]) == ("created", 1)


@pytest.mark.parametrize("title", ["", "   ", "x" * 201])
def test_an_article_title_is_one_to_two_hundred_characters(writer: Browser, title: str) -> None:
    project = create_project(writer)

    made = writer.post(f"/projects/{project['id']}/articles", json={"title": title})
    renamed = writer.patch(article_path(project), json={"title": title})

    for response in (made, renamed):
        assert response.status_code == 422, response.text
        assert response.json()["field"] == "title"


def test_a_project_with_several_articles_keeps_each_ones_text_and_versions_apart(
    writer: Browser,
) -> None:
    project = create_project(writer, document=NOTES)
    other = create_article(writer, project, document=doc(heading(1, "Another article")))
    etag = open_document(writer, project)["etag"]

    saved(writer, project, doc(paragraph(1, "The first article, changed.")), etag, checkpoint=True)

    assert open_document(writer, project, other)["document"] == doc(heading(1, "Another article"))
    assert [item["ordinal"] for item in revisions(writer, project)] == [2, 1]
    assert [item["ordinal"] for item in revisions(writer, project, other)] == [1]
    assert writer.get(f"{article_path(project, other)}/revisions/2").status_code == 404


def test_the_list_shows_the_article_saved_last_first_with_what_a_list_shows(
    writer: Browser, clock: SteppedClock
) -> None:
    project = create_project(writer, document=two_claims())
    clock.advance(minutes=1)
    second = create_article(writer, project, title="Second")
    clock.advance(minutes=1)
    third = create_article(writer, project, title="Third")
    assert [item["id"] for item in _articles(writer, project)] == [
        third["id"],
        second["id"],
        project["article"]["id"],
    ]

    clock.advance(minutes=1)
    etag = open_document(writer, project, second)["etag"]
    saved(writer, project, doc(paragraph(1, "Two words")), etag, article=second)
    writer.put(
        f"{article_path(project)}/comments/{COMMENT_ID}",
        json={"body": "Shorten this.", "quote": "6 of 10 tests passed"},
    )

    listed = _articles(writer, project)

    assert [item["id"] for item in listed] == [
        second["id"],
        third["id"],
        project["article"]["id"],
    ]
    by_id = {item["id"]: item for item in listed}
    first = by_id[project["article"]["id"]]
    assert (first["title"], first["revision_ordinal"], first["open_comment_count"]) == (
        "Notes on a failed retrieval eval",
        1,
        1,
    )
    assert first["claim_summary"] == {
        "unchecked": 2,
        "evidence_linked": 0,
        "needs_rechecking": 0,
        "unsupported": 0,
        "contradicted": 0,
        "resolved": 0,
    }
    assert first["findings"] == {"contradicted": 0, "unsupported": 0, "needs_rechecking": 0}
    assert (by_id[second["id"]]["word_count"], by_id[second["id"]]["open_comment_count"]) == (2, 0)
    third_summary = by_id[third["id"]]["claim_summary"]
    assert isinstance(third_summary, dict) and third_summary["unchecked"] == 0


def test_the_list_takes_the_same_queries_however_many_articles_there_are(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer, document=two_claims())

    def statements() -> int:
        found: list[str] = []

        def record(*arguments: object) -> None:
            found.append(str(arguments[2]))

        event.listen(runtime.engine, "before_cursor_execute", record)
        try:
            assert writer.get(f"/projects/{project['id']}/articles").status_code == 200
        finally:
            event.remove(runtime.engine, "before_cursor_execute", record)
        return len(found)

    few = statements()
    for number in range(6):
        made = create_article(writer, project, document=two_claims())
        writer.put(
            f"{article_path(project, made)}/comments/00000000-0000-4000-8000-00000000000{number}",
            json={"body": "Shorten this.", "quote": "6 of 10 tests passed"},
        )

    assert statements() == few


# ---------------------------------------------------------------- renaming


def test_renaming_an_article_stops_its_title_following_the_document_and_is_not_an_edit(
    writer: Browser, clock: SteppedClock
) -> None:
    project = create_project(writer, title="Retrieval evals", document=NOTES)
    path = article_path(project)
    clock.advance(minutes=5)

    renamed = writer.patch(path, json={"title": "  A better title "})

    assert renamed.status_code == 200
    assert (renamed.json()["title"], renamed.json()["title_is_custom"]) == ("A better title", True)
    assert renamed.json()["updated_at"] == project["article"]["updated_at"]
    etag = open_document(writer, project)["etag"]
    after = saved(writer, project, doc(heading(1, "Not the title")), etag)
    assert after["article"]["title"] == "A better title"
    assert writer.get(f"/projects/{project['id']}").json()["title"] == "Retrieval evals"


def test_renaming_a_project_leaves_its_articles_alone_and_a_save_leaves_its_name(
    writer: Browser,
) -> None:
    project = create_project(writer, document=NOTES)
    assert project["title"] == "Notes on a failed retrieval eval"

    writer.patch(f"/projects/{project['id']}", json={"title": "Retrieval evals"})
    saved(
        writer, project, doc(heading(1, "Changed heading")), open_document(writer, project)["etag"]
    )

    assert writer.get(f"/projects/{project['id']}").json()["title"] == "Retrieval evals"
    assert [item["title"] for item in _articles(writer, project)] == ["Changed heading"]


def test_saving_an_article_moves_its_project_up_the_list(
    writer: Browser, clock: SteppedClock
) -> None:
    older = create_project(writer, title="Older")
    clock.advance(minutes=1)
    newer = create_project(writer, title="Newer")
    assert [item["id"] for item in writer.get("/projects").json()] == [newer["id"], older["id"]]

    clock.advance(minutes=1)
    saved(writer, older, NOTES, open_document(writer, older)["etag"])

    assert [item["id"] for item in writer.get("/projects").json()] == [older["id"], newer["id"]]


# ---------------------------------------------------------------- deleting


def _fill(
    writer: Browser,
    runtime: Runtime,
    project: dict[str, object],
    article: dict[str, object],
    source: dict[str, Any],
) -> None:
    """Versions, a claim linked to the source, a comment with an edit proposed for it, and a
    review with a note in the article. A claim's id is unique across articles, so each article
    marks one of its own."""
    path = article_path(project, article)
    etag = open_document(writer, project, article)["etag"]
    document = doc(
        heading(1, "Notes"),
        claimed(2, str(article["id"])[:10], "6 of 10 tests passed"),
        paragraph(
            3, text("Shorten this.", {"type": "comment", "attrs": {"commentId": COMMENT_ID}})
        ),
    )
    saved(writer, project, document, etag, article=article, checkpoint=True)
    linked = writer.post(
        f"{path}/claims/{str(article['id'])[:10]}/evidence", json=passage(source, 1)
    )
    assert linked.status_code == 201, linked.text
    made = writer.put(
        f"{path}/comments/{COMMENT_ID}", json={"body": "Shorten this.", "quote": "Shorten this."}
    )
    assert made.status_code == 201, made.text
    with runtime.transaction() as session:
        session.add_all(
            [
                EditProposal(
                    id=f"proposal-{article['id']}",
                    article_id=str(article["id"]),
                    job_id="job-1",
                    in_scope=True,
                    target={},
                    original="Shorten this.",
                    replacement="Shorter.",
                    unverified_figures=[],
                    revision_ordinal=2,
                    status=ProposalStatus.PENDING,
                    created_at=runtime.clock(),
                ),
                Review(
                    id=f"review-{article['id']}",
                    article_id=str(article["id"]),
                    job_id="job-1",
                    verdict="nearly_ready",
                    summary="It reads well.",
                    revision_ordinal=2,
                    created_at=runtime.clock(),
                ),
            ]
        )
        session.flush()
        session.add_all(
            [
                EditProposalComment(
                    proposal_id=f"proposal-{article['id']}",
                    comment_id=COMMENT_ID,
                    article_id=str(article["id"]),
                ),
                ReviewNote(
                    id=f"note-{article['id']}",
                    review_id=f"review-{article['id']}",
                    article_id=str(article["id"]),
                    position=0,
                    kind=ReviewNoteKind.STYLE,
                    weight=NoteWeight.COULD,
                    body="Tighten the opening.",
                    scope=CommentScope.ARTICLE,
                    quote="",
                    status=NoteStatus.OPEN,
                ),
            ]
        )


def test_deleting_an_article_removes_what_hangs_from_it_and_leaves_the_rest(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer, document=NOTES)
    doomed, kept = create_article(writer, project), create_article(writer, project)
    notes = uploaded(writer, project["id"], "eval-run-notes.md", SOURCE_NOTES.encode())
    read_sources(runtime)
    notes = source(writer, project["id"], notes["id"])
    for article in (doomed, kept):
        _fill(writer, runtime, project, article, notes)
    me = user_id(writer)
    traced = trace(
        runtime,
        user_id=me,
        project_id=str(project["id"]),
        article_id=str(doomed["id"]),
        kind="draft_article",
    )
    with runtime.transaction() as session:
        queue = JobQueue(session)
        running_id = queue.enqueue(
            kind="review_article",
            user_id=me,
            project_id=str(project["id"]),
            article_id=str(doomed["id"]),
        ).id
        assert queue.claim(worker_id="w1") is not None
        job_id = queue.enqueue(
            kind="check_claims",
            user_id=me,
            project_id=str(project["id"]),
            article_id=str(doomed["id"]),
        ).id
    kept_claims = select(Claim.id).where(Claim.article_id == kept["id"])
    kept_links = _count(runtime, ClaimEvidence, ClaimEvidence.claim_id.in_(kept_claims))
    kept_events = _count(runtime, ClaimEvent, ClaimEvent.claim_id.in_(kept_claims))
    before = _count(runtime, ArtifactSnapshot)

    response = writer.delete(article_path(project, doomed))

    assert (response.status_code, response.content) == (204, b"")
    assert {item["id"] for item in _articles(writer, project)} == {
        kept["id"],
        project["article"]["id"],
    }
    assert writer.get(f"/projects/{project['id']}").json()["article_count"] == 2
    for model in (
        Revision,
        Claim,
        Comment,
        EditProposal,
        EditProposalComment,
        Review,
        ReviewNote,
    ):
        assert _count(runtime, model, model.article_id == doomed["id"]) == 0, model
        assert _count(runtime, model, model.article_id == kept["id"]) > 0, model
    # What hangs from a claim goes with it: only the other article's links and events are left.
    assert kept_links > 0 and kept_events > 0
    assert (_count(runtime, ClaimEvidence), _count(runtime, ClaimEvent)) == (
        kept_links,
        kept_events,
    )
    # Its versions' snapshot rows go with it: two of its own (the first, and the saved one).
    assert before - _count(runtime, ArtifactSnapshot) == 2
    with runtime.read_transaction() as session:
        for stopped in (job_id, running_id):
            job = session.get_one(Job, stopped)
            assert (job.project_id, job.article_id, job.status) == (
                project["id"],
                None,
                JobStatus.CANCELLED,
            ), stopped
        operation = session.get_one(Operation, traced.operation.id)
        assert (operation.project_id, operation.article_id) == (project["id"], None)
    listed = writer.get(f"/projects/{project['id']}/traces").json()["operations"]
    assert [(item["id"], item["article_id"]) for item in listed] == [(traced.operation.id, None)]
    for path in ("document", "revisions", "claims", "comments", "review", "draft"):
        gone = writer.get(f"{article_path(project, doomed)}/{path}")
        assert (gone.status_code, gone.json()) == (404, {"detail": "No such article."}), path
    assert writer.delete(article_path(project, doomed)).status_code == 404


def test_deleting_an_article_leaves_the_sources_and_a_project_may_have_none(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer, document=NOTES)
    pasted = writer.post(
        f"/projects/{project['id']}/sources/text", json={"name": "Notes", "text": "6 of 10"}
    )
    assert pasted.status_code == 201

    deleted = writer.delete(article_path(project))

    assert deleted.status_code == 204
    assert _articles(writer, project) == []
    shown = writer.get(f"/projects/{project['id']}").json()
    assert (shown["article_count"], shown["source_count"]) == (0, 1)
    assert [item["article_count"] for item in writer.get("/projects").json()] == [0]
    again = create_article(writer, project, title="Starting again")
    assert [item["id"] for item in _articles(writer, project)] == [again["id"]]


def test_deleting_a_project_deletes_all_its_articles(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer, document=NOTES)
    create_article(writer, project)

    assert writer.delete(f"/projects/{project['id']}").status_code == 204

    assert _count(runtime, Article) == 0
    assert _count(runtime, Project) == 0
    assert _count(runtime, Revision) == 0


# ---------------------------------------------------------------- copying


def test_a_copy_has_the_current_text_and_nothing_else(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer, title="Retrieval evals", document=NOTES)
    original = project["article"]
    linked = origin_of("src-1", 1, ["test", "passed"], [1])
    document = doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(
            2,
            text("We ran it and ", {"type": "bold"}),
            text("6 of 10 tests passed", claim(CLAIM), comment(COMMENT_ID)),
            ". Done.",
        ),
        table(3, ["Test", "Passed"], ["Q1", "yes"], origin=linked),
    )
    etag = open_document(writer, project)["etag"]
    saved(writer, project, doc(paragraph(1, "An earlier version.")), etag, checkpoint=True)
    etag = open_document(writer, project)["etag"]
    saved(writer, project, document, etag, checkpoint=True)
    writer.put(
        f"{article_path(project)}/comments/{COMMENT_ID}",
        json={"body": "Shorten this.", "quote": "6 of 10 tests passed"},
    )
    _fill_review(runtime, str(original["id"]))

    response = writer.post(f"{article_path(project)}/duplicate")

    assert response.status_code == 201, response.text
    copy = response.json()
    assert copy["id"] != original["id"]
    assert (copy["project_id"], copy["revision_ordinal"], copy["title_is_custom"]) == (
        project["id"],
        1,
        True,
    )
    assert copy["title"] == "Notes on a failed retrieval eval (copy)"
    opened = open_document(writer, project, copy)
    assert opened["revision"]["kind"] == "created"
    text_of_copy = opened["document"]
    marks = [
        mark["type"]
        for block in text_of_copy["content"]
        for node in block.get("content", ())
        if isinstance(node, dict)
        for mark in node.get("marks", ())
    ]
    assert marks == ["bold"]
    assert text_of_copy["content"][1]["content"][1]["text"] == "6 of 10 tests passed. Done."
    assert text_of_copy["content"][2]["attrs"]["origin"] == linked
    # Its own versions, claims, comments and reviews: none.
    assert [item["ordinal"] for item in revisions(writer, project, copy)] == [1]
    assert writer.get(f"{article_path(project, copy)}/claims").json()["claims"] == []
    assert writer.get(f"{article_path(project, copy)}/comments").json()["comments"] == []
    assert writer.get(f"{article_path(project, copy)}/review").json()["review"] is None
    # The original is as it was.
    assert [item["ordinal"] for item in revisions(writer, project)] == [3, 2, 1]
    assert [
        item["id"] for item in writer.get(f"{article_path(project)}/claims").json()["claims"]
    ] == [CLAIM]
    assert [
        item["id"] for item in writer.get(f"{article_path(project)}/comments").json()["comments"]
    ] == [COMMENT_ID]
    assert writer.get(f"/projects/{project['id']}").json()["article_count"] == 2


def _fill_review(runtime: Runtime, article_id: str) -> None:
    with runtime.transaction() as session:
        session.add(
            Review(
                id="review-original",
                article_id=article_id,
                job_id="job-1",
                verdict="nearly_ready",
                summary="It reads well.",
                revision_ordinal=1,
                created_at=runtime.clock(),
            )
        )


def test_a_copy_of_a_copy_has_one_suffix_per_copy_and_a_title_that_fits(writer: Browser) -> None:
    project = create_project(writer, document=NOTES)
    long_title = "T" * 200
    writer.patch(article_path(project), json={"title": long_title})

    copy = writer.post(f"{article_path(project)}/duplicate").json()
    again = writer.post(f"{article_path(project, copy)}/duplicate").json()

    assert copy["title"] == "T" * 193 + " (copy)"
    assert again["title"] == "T" * 193 + " (copy)"
    assert len(copy["title"]) == 200


def test_a_copy_is_the_current_text_even_when_the_article_was_never_saved_past_its_first(
    writer: Browser,
) -> None:
    project = create_project(writer)

    copy = writer.post(f"{article_path(project)}/duplicate").json()

    assert (copy["title"], copy["word_count"]) == ("Untitled (copy)", 0)


# ---------------------------------------------------------------- whose they are


def test_an_article_is_not_found_under_another_project(writer: Browser) -> None:
    one, two = create_project(writer), create_project(writer)
    wrong = f"/projects/{two['id']}/articles/{one['article']['id']}"

    for method, tail in (
        ("GET", "/document"),
        ("GET", "/revisions"),
        ("PATCH", ""),
        ("DELETE", ""),
        ("POST", "/duplicate"),
    ):
        response = writer.request(
            method, wrong + tail, json={"title": "x"} if method == "PATCH" else None
        )
        assert (response.status_code, response.json()) == (404, {"detail": "No such article."}), (
            f"{method} {tail}"
        )
    assert [item["id"] for item in _articles(writer, one)] == [one["article"]["id"]]
    assert [item["id"] for item in _articles(writer, two)] == [two["article"]["id"]]


def test_the_routes_of_an_article_were_not_kept_at_their_old_paths(writer: Browser) -> None:
    project = create_project(writer)
    base = f"/projects/{project['id']}"

    for method, tail in (
        ("GET", "/document"),
        ("GET", "/revisions"),
        ("GET", "/claims"),
        ("GET", "/comments"),
        ("GET", "/draft"),
        ("GET", "/revision"),
        ("GET", "/review"),
        ("GET", "/tables"),
        ("POST", "/proposals/decisions"),
    ):
        assert writer.request(method, base + tail).status_code == 404, f"{method} {tail}"
