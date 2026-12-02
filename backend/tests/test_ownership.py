"""Ownership: nobody reaches another user's rows by changing an identifier."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from account_helpers import WRITER_PASSWORD, WRITER_TWO_PASSWORD, Browser, add_user, enrol
from claim_helpers import CLAIM, article, passage
from connection_helpers import KEY, MODEL, Clients, connection, probed, run_test, save, saved
from document_helpers import origin_of, table, table_id
from groundscribe.accounts.errors import NotFound
from groundscribe.accounts.ownership import load_owned
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentScope, ProposalStatus
from groundscribe.comments.models import EditProposal, EditProposalComment
from groundscribe.connections.models import ConnectionTest, ModelConnection
from groundscribe.document import Document
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.reviewing.enums import NoteStatus, ReviewNoteKind, ReviewVerdict
from groundscribe.reviewing.models import Review, ReviewNote
from ownership_harness import (
    BODIES,
    BODY_IDS,
    COMMENT_BODY,
    EXEMPT_ROUTES,
    FILES,
    LISTING_ROUTES,
    OWNED_ROUTES,
    OWNER_STATUS,
    PROPOSAL,
    QUERIES,
    REVIEW_BRIEF,
    assert_cannot_reach,
    send,
)
from project_helpers import article_path, create_article, create_project, open_document
from project_helpers import saved as saved_document
from source_helpers import read_sources, source, sources, uploaded
from trace_helpers import trace

#: The id of the note of the review the writer has.
REVIEW_NOTE = "reviewnote01"

#: The id of a claim in the article that is not the writer's first.
OTHER_CLAIM = "claim00002"

#: The writer's source: a sentence to cite, and a table to copy from.
NOTES = b"6 of 10 tests passed.\n\n| test | passed |\n| --- | --- |\n| Q1 | yes |\n"


def _with_a_table(document: Document, source_id: str) -> Document:
    """``document`` followed by a table copied from the first table of the source."""
    linked = origin_of(source_id, 1, ["test", "passed"], [1])
    return {
        **document,
        "content": [
            *document["content"],
            table(1, ["Test", "Passed"], ["Q1", "yes"], origin=linked),
        ],
    }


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
    key = writer.post("/settings/access-keys", json={"name": "the writer's laptop"}).json()
    saved(writer)
    project = create_project(writer, title="The writer's article", document=article())
    notes = uploaded(writer, project["id"], "eval-run-notes.md", NOTES)
    read_sources(runtime)
    saved_document(
        writer,
        project,
        _with_a_table(article(), notes["id"]),
        open_document(writer, project)["etag"],
    )
    linked = writer.post(
        f"{article_path(project)}/claims/{CLAIM}/evidence",
        json=passage(source(writer, project["id"], notes["id"]), 0),
    )
    assert linked.status_code == 201, linked.text
    comment_id = "00000000-0000-4000-8000-000000000001"
    made = writer.put(
        f"{article_path(project)}/comments/{comment_id}",
        json={"body": COMMENT_BODY, "quote": "A sentence."},
    )
    assert made.status_code == 201, made.text
    article_id = project["article"]["id"]
    _suggest(runtime, article_id, comment_id)
    _review(runtime, article_id)
    traced = trace(runtime, user_id=me["id"], project_id=project["id"], article_id=article_id)
    return {
        "operation_id": traced.operation.id,
        "call_id": traced.calls[0].id,
        "comment_id": comment_id,
        "note_id": REVIEW_NOTE,
        "job_id": job.id,
        "key_id": key["id"],
        "session_id": own_session["id"],
        "project_id": project["id"],
        "article_id": article_id,
        "source_id": notes["id"],
        "table_id": table_id(1),
        "claim_id": CLAIM,
        "evidence_id": linked.json()["evidence"][0]["id"],
    }


def _review(runtime: Runtime, article_id: str) -> None:
    """A finished review of the article, with one note that is still open."""
    with runtime.transaction() as session:
        session.add(
            Review(
                id="review0001",
                article_id=article_id,
                job_id="job-2",
                verdict=ReviewVerdict.NEARLY_READY,
                summary="It reads well.",
                brief=None,
                revision_ordinal=1,
                created_at=runtime.clock(),
            )
        )
        session.flush()
        session.add(
            ReviewNote(
                id=REVIEW_NOTE,
                review_id="review0001",
                article_id=article_id,
                position=0,
                kind=ReviewNoteKind.STYLE,
                body="Tighten the opening.",
                scope=CommentScope.ARTICLE,
                quote="",
                target=None,
                status=NoteStatus.OPEN,
            )
        )


def _suggest(runtime: Runtime, article_id: str, comment_id: str) -> None:
    """An edit suggested for the comment about text elsewhere, which leaves the comment alone."""
    with runtime.transaction() as session:
        session.add(
            EditProposal(
                id=PROPOSAL,
                article_id=article_id,
                job_id="job-1",
                in_scope=False,
                target={
                    "kind": "range",
                    "block_id": "b000000001",
                    "start": 0,
                    "end": 3,
                    "quote": "abc",
                },
                original="abc",
                replacement="abd",
                unverified_figures=[],
                revision_ordinal=1,
                status=ProposalStatus.PENDING,
                created_at=runtime.clock(),
            )
        )
        session.flush()
        session.add(
            EditProposalComment(proposal_id=PROPOSAL, comment_id=comment_id, article_id=article_id)
        )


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
    _assert_project_untouched(writer, writers_rows)
    _assert_source_untouched(writer, writers_rows)
    _assert_claim_untouched(writer, writers_rows)
    _assert_draft_untouched(writer, writers_rows)
    _assert_comments_untouched(writer, writers_rows)
    _assert_review_untouched(writer, writers_rows)
    _assert_traces_untouched(writer, writers_rows)


def test_an_administrator_cannot_reach_a_users_rows_either(
    admin: Browser, writer: Browser, writers_rows: dict[str, str]
) -> None:
    assert_cannot_reach(admin, writers_rows)

    assert writer.user() is not None
    _assert_project_untouched(writer, writers_rows)
    _assert_source_untouched(writer, writers_rows)
    _assert_claim_untouched(writer, writers_rows)
    _assert_draft_untouched(writer, writers_rows)
    _assert_comments_untouched(writer, writers_rows)
    _assert_review_untouched(writer, writers_rows)
    _assert_traces_untouched(writer, writers_rows)


def _article_of(rows: dict[str, str]) -> str:
    """The route prefix of the writer's article."""
    return f"/projects/{rows['project_id']}/articles/{rows['article_id']}"


def _assert_project_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither saved over, restored, renamed nor deleted by the walk, and holding one article."""
    project = writer.get(f"/projects/{rows['project_id']}").json()
    assert (project["title"], project["article_count"]) == ("The writer's article", 1)
    opened = writer.get(f"{_article_of(rows)}/document").json()
    assert opened["article"]["id"] == rows["article_id"]
    assert (opened["revision"]["ordinal"], opened["revision"]["name"]) == (2, None)


def _assert_source_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither added to, renamed, replaced nor deleted by the walk."""
    (listed,) = sources(writer, rows["project_id"])
    detail = source(writer, rows["project_id"], rows["source_id"])
    assert (listed["name"], listed["role"], len(detail["revisions"])) == (
        "eval-run-notes.md",
        "source",
        1,
    )


def _assert_claim_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither resolved, reopened, linked to, nor unlinked by the walk."""
    found = writer.get(f"{_article_of(rows)}/claims/{rows['claim_id']}").json()
    assert (found["state"], [link["id"] for link in found["evidence"]]) == (
        "needs_rechecking",
        [rows["evidence_id"]],
    )
    assert [event["kind"] for event in found["events"]] == ["created", "evidence_attached"]


def _assert_draft_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither asked for nor stopped by the walk."""
    assert writer.get(f"{_article_of(rows)}/draft").json() == {
        "running_job_id": None,
        "last": None,
    }


def _assert_comments_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither changed, removed, fixed, nor decided about by the walk."""
    listed = writer.get(f"{_article_of(rows)}/comments").json()
    assert [(item["id"], item["body"], item["status"]) for item in listed["comments"]] == [
        (rows["comment_id"], COMMENT_BODY, "pending")
    ]
    assert [(item["id"], item["status"]) for item in listed["proposals"]] == [(PROPOSAL, "pending")]
    assert listed["run"] == {"running_job_id": None, "last": None}


def _assert_review_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither asked for, stopped, given a line, nor decided about by the walk."""
    shown = writer.get(f"{_article_of(rows)}/review").json()
    assert (shown["brief"], shown["running"]) == (None, None)
    assert REVIEW_BRIEF not in str(shown)
    assert [(item["id"], item["status"]) for item in shown["review"]["notes"]] == [
        (REVIEW_NOTE, "open")
    ]


def _assert_traces_untouched(writer: Browser, rows: dict[str, str]) -> None:
    """Neither deleted nor read by the walk: the operation and its call are still there."""
    listed = writer.get(f"/projects/{rows['project_id']}/traces").json()
    assert [item["id"] for item in listed["operations"]] == [rows["operation_id"]]
    call = writer.get(f"/settings/traces/{rows['operation_id']}/calls/{rows['call_id']}")
    assert call.status_code == 200


def test_an_article_is_not_reached_through_another_project_of_the_same_writer(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    elsewhere = {**writers_rows, "project_id": create_project(writer)["id"]}

    for method, template in OWNED_ROUTES:
        if "{article_id}" in template:
            response = send(writer, method, template, elsewhere)
            assert (response.status_code, response.json()) == (
                404,
                {"detail": "No such article."},
            ), f"{method} {template}"
    _assert_project_untouched(writer, writers_rows)
    _assert_source_untouched(writer, writers_rows)
    _assert_claim_untouched(writer, writers_rows)
    _assert_draft_untouched(writer, writers_rows)
    _assert_comments_untouched(writer, writers_rows)
    _assert_review_untouched(writer, writers_rows)
    _assert_traces_untouched(writer, writers_rows)


def test_a_claim_is_not_reached_through_another_article_of_the_same_project(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    other = create_article(writer, {"id": writers_rows["project_id"]})
    elsewhere = {**writers_rows, "article_id": other["id"]}

    for method, template in OWNED_ROUTES:
        if "{claim_id}" in template:
            response = send(writer, method, template, elsewhere)
            assert (response.status_code, response.json()) == (404, {"detail": "No such claim."}), (
                f"{method} {template}"
            )
    _assert_claim_untouched(writer, writers_rows)


def test_a_comment_is_not_reached_through_another_article_of_the_same_project(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    other = create_article(writer, {"id": writers_rows["project_id"]})
    elsewhere = {**writers_rows, "article_id": other["id"]}

    for method, template in OWNED_ROUTES:
        if template.endswith("/comments/{comment_id}") and method == "DELETE":
            response = send(writer, method, template, elsewhere)
            assert (response.status_code, response.json()) == (
                404,
                {"detail": "No such comment."},
            ), f"{method} {template}"
    _assert_comments_untouched(writer, writers_rows)


def _sibling(writer: Browser, rows: dict[str, str], **fields: str) -> dict[str, str]:
    """The rows as the walk names them, with the article of the project that is not theirs."""
    other = create_article(
        writer, {"id": rows["project_id"]}, document=article(claim_id=OTHER_CLAIM)
    )
    return {**rows, "article_id": other["id"], **fields}


def _walk(
    writer: Browser, rows: dict[str, str], *, ending: str, method: str | None = None
) -> list[tuple[int, object]]:
    """What each route ending in ``ending`` answers to ``rows``."""
    return [
        (response.status_code, response.json())
        for verb, template in OWNED_ROUTES
        if template.endswith(ending) and method in (None, verb)
        for response in [send(writer, verb, template, rows)]
    ]


def test_a_review_note_is_not_decided_through_another_article_of_the_same_project(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    elsewhere = _sibling(writer, writers_rows)

    assert _walk(writer, elsewhere, ending="/notes/{note_id}/decision") == [
        (404, {"detail": "No such note."})
    ]
    _assert_review_untouched(writer, writers_rows)


def test_an_edit_is_not_decided_through_another_article_of_the_same_project(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    elsewhere = _sibling(writer, writers_rows)

    assert _walk(writer, elsewhere, ending="/proposals/decisions") == [
        (404, {"detail": "No such edit."})
    ]
    _assert_comments_untouched(writer, writers_rows)


def test_a_link_of_another_article_is_not_removed_through_a_claim_of_this_one(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    elsewhere = _sibling(writer, writers_rows, claim_id=OTHER_CLAIM)

    assert _walk(writer, elsewhere, ending="/evidence/{evidence_id}", method="DELETE") == [
        (404, {"detail": "No such evidence."})
    ]
    _assert_claim_untouched(writer, writers_rows)


def test_a_comment_written_through_another_article_of_the_same_project_is_that_ones_own(
    writer: Browser, writers_rows: dict[str, str]
) -> None:
    elsewhere = _sibling(writer, writers_rows)
    written = writer.put(
        f"{_article_of(elsewhere)}/comments/{writers_rows['comment_id']}",
        json={"body": "Written through the other article.", "quote": "A sentence."},
    )

    assert (written.status_code, written.json()["body"]) == (
        201,
        "Written through the other article.",
    )
    _assert_comments_untouched(writer, writers_rows)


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
    assert set(BODY_IDS) <= set(BODIES)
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


# ---------------------------------------------------------------- model connections
#
# Their routes have no identifier to change: the connection is the signed-in
# user's, so what is checked is that no session ever reaches another's.


def test_each_user_only_ever_sees_and_changes_their_own_connection(
    writer: Browser, writer2: Browser, runtime: Runtime, clients: Clients
) -> None:
    mine = saved(writer, name="The writer's", api_key="sk-test-writer-only")
    writers_test = probed(writer)

    assert connection(writer2) is None
    assert writer2.delete("/settings/model-connection").status_code == 204
    assert connection(writer) == mine
    refused = run_test(writer2, api_key=None, keep_api_key=True)
    assert refused.status_code == 409
    assert save(writer2, api_key=None, keep_api_key=True).status_code == 409
    theirs = saved(writer2, name="The second writer's", model="other-model", api_key=None)
    attached = saved(writer2, test_id=writers_test["test_id"], api_key=None, model=MODEL)

    assert connection(writer) == mine
    assert theirs["id"] != mine["id"]
    assert (attached["id"], attached["has_api_key"], attached["test_report"]) == (
        theirs["id"],
        False,
        None,
    )
    assert all(built.api_key != "sk-test-writer-only" for built in clients.built)
    assert "sk-test-writer-only" not in "".join(response.text for response in writer2.history)
    with runtime.read_transaction() as session:
        owners = set(session.scalars(select(ModelConnection.user_id)))
        tests = session.execute(select(func.count()).select_from(ConnectionTest)).scalar_one()
    assert len(owners) == 2
    assert tests == 1


def test_an_administrator_has_a_connection_of_their_own_and_no_route_to_anyone_elses(
    admin: Browser, writer: Browser
) -> None:
    saved(writer, name="The writer's", api_key=KEY)

    assert connection(admin) is None
    users = admin.get("/admin/users")
    assert {field for user in users.json() for field in user} == {
        "id",
        "login",
        "display_name",
        "role",
        "status",
        "created_at",
    }
    assert [needle for needle in (KEY, "The writer's", MODEL) if needle in users.text] == []


def test_disabling_a_user_keeps_their_connection(
    admin: Browser, writer: Browser, runtime: Runtime
) -> None:
    mine = saved(writer)
    (user,) = [user for user in admin.get("/admin/users").json() if user["login"] == "writer"]

    assert admin.post(f"/admin/users/{user['id']}/disable").status_code == 200

    with runtime.read_transaction() as session:
        assert session.execute(select(func.count()).select_from(ModelConnection)).scalar_one() == 1
    assert admin.post(f"/admin/users/{user['id']}/enable").status_code == 200
    assert writer.sign_in("writer", WRITER_PASSWORD).status_code == 200
    assert connection(writer) == mine
