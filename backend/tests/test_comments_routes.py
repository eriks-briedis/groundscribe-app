"""Making, changing, listing and removing comments over HTTP."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from document_helpers import doc, paragraph
from editing_helpers import (
    FIRST,
    SECOND,
    SENTENCE,
    THIRD,
    comment_status,
    comment_url,
    listing,
    marked,
    proposal_rows,
    propose,
    put,
)
from groundscribe.api.csrf import CSRF_HEADER, MISSING_TOKEN
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.comments.limits import (
    MAX_BODY_CHARS,
    MAX_COMMENTS_KEPT,
    MAX_COMMENTS_PER_ARTICLE,
    MAX_QUOTE_CHARS,
)
from groundscribe.comments.models import Comment, EditProposal
from project_helpers import article_path, create_article


def _article(writer: Browser, runtime: Runtime, *ids: str) -> Article:
    return Article(writer, runtime, marked(*(ids or (FIRST,))))


# ---------------------------------------------------------------- listing


def test_a_new_article_has_no_comments_and_no_run(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)

    assert listing(run) == {
        "comments": [],
        "proposals": [],
        "run": {"running_job_id": None, "last": None},
    }


def test_comments_are_listed_oldest_first_with_what_the_writer_wrote(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    assert put(run, SECOND, "Second one.").status_code == 201
    clock.advance(seconds=1)
    assert put(run, FIRST, "First one.").status_code == 201

    found = listing(run)["comments"]

    assert [(item["id"], item["body"]) for item in found] == [
        (SECOND, "Second one."),
        (FIRST, "First one."),
    ]
    assert set(found[0]) == {
        "id",
        "body",
        "quote",
        "scope",
        "status",
        "error",
        "created_at",
        "updated_at",
    }
    assert (found[0]["status"], found[0]["error"], found[0]["quote"], found[0]["scope"]) == (
        "pending",
        None,
        SENTENCE,
        "selection",
    )


# ---------------------------------------------------------------- making and changing


def test_a_comment_is_made_with_201_and_found_again_with_200(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    made = put(run, body="  Make this shorter.  ", quote=f"  {SENTENCE}  ")
    again = put(run, body="Make this shorter.")

    assert (made.status_code, again.status_code) == (201, 200)
    assert made.json() == again.json()
    assert (made.json()["body"], made.json()["quote"]) == ("Make this shorter.", SENTENCE)
    assert len(listing(run)["comments"]) == 1


def test_the_quote_is_kept_from_when_the_comment_was_made(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run, quote="Original selection.")

    changed = put(run, body="New words.", quote="A different selection.")

    assert (changed.status_code, changed.json()["quote"]) == (200, "Original selection.")


def test_a_quote_longer_than_the_limit_is_cut(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)

    made = put(run, quote="x" * (MAX_QUOTE_CHARS + 500))

    assert len(made.json()["quote"]) == MAX_QUOTE_CHARS


@pytest.mark.parametrize(
    "bad",
    ["not-a-uuid", "00000000-0000-4000-8000-00000000000G", "ABCDEF00-0000-4000-8000-000000000001"],
)
def test_an_id_that_is_not_a_lower_case_uuid_is_refused_with_a_sentence(
    writer: Browser, runtime: Runtime, bad: str
) -> None:
    run = _article(writer, runtime)

    response = put(run, bad)

    assert (response.status_code, response.json()) == (
        422,
        {"detail": "A comment id must be a UUID.", "field": "comment_id"},
    )
    assert listing(run)["comments"] == []


@pytest.mark.parametrize("body", ["", "   \n\t "])
def test_words_that_are_empty_are_refused(writer: Browser, runtime: Runtime, body: str) -> None:
    run = _article(writer, runtime)

    response = put(run, body=body)

    assert (response.status_code, response.json()) == (
        422,
        {"detail": "Write what the model should do with the text.", "field": "body"},
    )


def test_words_over_the_limit_are_refused_and_words_at_it_are_not(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    assert put(run, body="x" * MAX_BODY_CHARS).status_code == 201
    refused = put(run, SECOND, body="x" * (MAX_BODY_CHARS + 1))

    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "A comment can be up to 2000 characters.", "field": "body"},
    )


def test_the_words_of_a_comment_are_changed_in_place_and_it_waits_again(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(runtime, run, FIRST)
    with runtime.transaction() as session:
        session.get_one(Comment, (run.id, FIRST)).error = "An old sentence."

    changed = put(run, body="Make it longer instead.")

    assert changed.status_code == 200
    assert (comment_status(run)["body"], comment_status(run)["status"]) == (
        "Make it longer instead.",
        "pending",
    )
    assert comment_status(run)["error"] is None
    assert proposal_rows(runtime) == {"proposal0001": ProposalStatus.REJECTED}
    assert listing(run)["proposals"] == []


def test_changing_the_words_rejects_a_proposal_shared_with_another_comment_and_frees_both(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    put(run, FIRST)
    put(run, SECOND)
    propose(runtime, run, FIRST, SECOND)

    put(run, FIRST, "Changed.")

    assert proposal_rows(runtime) == {"proposal0001": ProposalStatus.REJECTED}
    assert [(c["id"], c["status"]) for c in listing(run)["comments"]] == [
        (FIRST, "pending"),
        (SECOND, "pending"),
    ]


def test_the_same_words_change_nothing_even_for_a_comment_whose_edit_was_accepted(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(
        runtime, run, FIRST, status=ProposalStatus.ACCEPTED, comment_status=CommentStatus.APPLIED
    )

    again = put(run)

    assert (again.status_code, again.json()["status"]) == (200, "applied")
    assert proposal_rows(runtime) == {"proposal0001": ProposalStatus.ACCEPTED}


def test_new_words_for_a_comment_whose_edit_was_accepted_are_refused(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(
        runtime, run, FIRST, status=ProposalStatus.ACCEPTED, comment_status=CommentStatus.APPLIED
    )

    response = put(run, body="Something else.")

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "The edit for this comment was accepted. Add a new comment instead."},
    )
    assert comment_status(run)["body"] == "Make this shorter."


def test_an_article_holds_at_most_200_comments_in_its_text(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    with runtime.transaction() as session:
        for number in range(MAX_COMMENTS_PER_ARTICLE):
            session.add(
                Comment(
                    article_id=run.id,
                    id=f"00000000-0000-4000-9000-{number:012d}",
                    body="Words.",
                    quote="",
                    status=CommentStatus.PENDING,
                    created_at=runtime.clock(),
                    updated_at=runtime.clock(),
                )
            )

    refused = put(run)
    existing = put(run, "00000000-0000-4000-9000-000000000000", body="Changed words.")

    assert (refused.status_code, refused.json()) == (
        409,
        {"detail": "An article can hold 200 comments. Remove one to add another."},
    )
    assert existing.status_code == 200


def test_comments_whose_marks_left_the_article_do_not_count_towards_the_limit(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    with runtime.transaction() as session:
        for number in range(MAX_COMMENTS_PER_ARTICLE):
            session.add(
                Comment(
                    article_id=run.id,
                    id=f"00000000-0000-4000-9000-{number:012d}",
                    body="Words.",
                    quote="",
                    status=CommentStatus.PENDING,
                    detached_at=runtime.clock(),
                    created_at=runtime.clock(),
                    updated_at=runtime.clock(),
                )
            )

    assert put(run).status_code == 201
    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]


def _removed_comments(runtime: Runtime, article_id: str, count: int) -> None:
    """``count`` comments whose marks left the article, removed in the order of their numbers."""
    with runtime.transaction() as session:
        for number in range(count):
            session.add(
                Comment(
                    article_id=article_id,
                    id=f"00000000-0000-4000-9000-{number:012d}",
                    body="Words.",
                    quote="",
                    status=CommentStatus.PENDING,
                    detached_at=runtime.clock() + timedelta(seconds=number),
                    created_at=runtime.clock(),
                    updated_at=runtime.clock(),
                )
            )


def _comment_ids(runtime: Runtime, article_id: str) -> set[str]:
    with runtime.read_transaction() as session:
        return set(session.scalars(select(Comment.id).where(Comment.article_id == article_id)))


def test_an_article_keeps_a_thousand_comments_and_forgets_the_ones_removed_longest_ago(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    _removed_comments(runtime, run.id, MAX_COMMENTS_KEPT)
    propose(runtime, run, "00000000-0000-4000-9000-000000000000", comment_status=None)

    assert put(run).status_code == 201

    kept = _comment_ids(runtime, run.id)
    assert len(kept) == MAX_COMMENTS_KEPT
    assert FIRST in kept
    assert "00000000-0000-4000-9000-000000000000" not in kept
    assert "00000000-0000-4000-9000-000000000001" in kept
    assert proposal_rows(runtime) == {}


def test_two_articles_may_use_one_comment_id(writer: Browser, runtime: Runtime) -> None:
    first = _article(writer, runtime)
    second = _article(writer, runtime)

    assert put(first, body="One.").status_code == 201
    assert put(second, body="Two.").status_code == 201
    assert comment_status(first)["body"] == "One."
    assert comment_status(second)["body"] == "Two."


def test_the_comments_of_another_article_of_the_project_are_not_listed(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    assert put(run).status_code == 201
    other = create_article(writer, run.project)

    response = writer.get(f"{article_path(run.project, other)}/comments")

    assert response.status_code == 200
    assert response.json()["comments"] == []
    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]


# ---------------------------------------------------------------- removing


def test_a_comment_is_removed_and_a_second_removal_finds_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    put(run, FIRST)
    put(run, SECOND)

    removed = writer.delete(comment_url(run, "comments", FIRST))
    again = writer.delete(comment_url(run, "comments", FIRST))

    assert (removed.status_code, removed.content) == (204, b"")
    assert (again.status_code, again.json()) == (404, {"detail": "No such comment."})
    assert [item["id"] for item in listing(run)["comments"]] == [SECOND]


def test_removing_a_comment_removes_every_edit_only_it_had_whatever_became_of_it(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(runtime, run, FIRST)
    propose(runtime, run, FIRST, proposal_id="proposal0002", in_scope=False, comment_status=None)
    propose(runtime, run, FIRST, proposal_id="proposal0003", status=ProposalStatus.STALE)
    propose(runtime, run, FIRST, proposal_id="proposal0004", status=ProposalStatus.ACCEPTED)

    writer.delete(comment_url(run, "comments", FIRST))

    assert proposal_rows(runtime) == {}
    assert listing(run)["proposals"] == []


def test_a_proposal_shared_with_another_comment_stays_for_the_other_one(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    put(run, FIRST)
    put(run, SECOND)
    propose(runtime, run, FIRST, SECOND)

    writer.delete(comment_url(run, "comments", FIRST))

    shown = listing(run)
    assert proposal_rows(runtime) == {"proposal0001": ProposalStatus.PENDING}
    assert [(p["id"], p["comment_ids"], p["status"]) for p in shown["proposals"]] == [
        ("proposal0001", [SECOND], "pending")
    ]
    assert comment_status(run, SECOND)["status"] == "proposed"


def test_removing_a_comment_whose_edit_was_accepted_leaves_the_article_and_no_rows(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(
        runtime, run, FIRST, status=ProposalStatus.ACCEPTED, comment_status=CommentStatus.APPLIED
    )

    writer.delete(comment_url(run, "comments", FIRST))

    assert proposal_rows(runtime) == {}
    assert listing(run) == {
        "comments": [],
        "proposals": [],
        "run": {"running_job_id": None, "last": None},
    }


def test_a_comment_that_is_not_an_id_is_not_found_when_removed(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    response = writer.delete(comment_url(run, "comments", "not-a-uuid"))

    assert (response.status_code, response.json()) == (404, {"detail": "No such comment."})


# ---------------------------------------------------------------- what is listed


def test_a_comment_whose_mark_left_the_article_is_not_listed_and_is_again_when_it_returns(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(runtime, run, FIRST)

    run.save(doc(paragraph(1, "No marks left.")))

    assert listing(run)["comments"] == []
    assert listing(run)["proposals"] == []

    run.save(marked(FIRST))

    shown = listing(run)
    assert [item["id"] for item in shown["comments"]] == [FIRST]
    assert [item["id"] for item in shown["proposals"]] == ["proposal0001"]


def test_proposals_are_listed_oldest_first_and_unless_rejected(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime, FIRST, SECOND, THIRD)
    for comment_id in (FIRST, SECOND, THIRD):
        put(run, comment_id)
    for proposal_id, comment_id, status in (
        ("p-pending", FIRST, ProposalStatus.PENDING),
        ("p-accepted", SECOND, ProposalStatus.ACCEPTED),
        ("p-stale", THIRD, ProposalStatus.STALE),
        ("p-rejected", FIRST, ProposalStatus.REJECTED),
    ):
        clock.advance(seconds=1)
        propose(runtime, run, comment_id, proposal_id=proposal_id, status=status)

    shown = listing(run)["proposals"]

    assert [(p["id"], p["status"]) for p in shown] == [
        ("p-pending", "pending"),
        ("p-accepted", "accepted"),
        ("p-stale", "stale"),
    ]
    assert set(shown[0]) == {
        "id",
        "job_id",
        "comment_ids",
        "in_scope",
        "target",
        "original",
        "replacement",
        "note",
        "unverified_figures",
        "revision_ordinal",
        "status",
        "created_at",
        "decided_at",
    }


def test_a_proposal_shows_its_target_in_the_shape_of_its_kind(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    propose(runtime, run, FIRST)
    with runtime.transaction() as session:
        session.get_one(EditProposal, "proposal0001").target = {
            "kind": "blocks",
            "block_ids": ["b000000002", "b000000003"],
            "quote": "One\n\nTwo",
        }

    (shown,) = listing(run)["proposals"]

    assert shown["target"] == {
        "kind": "blocks",
        "block_ids": ["b000000002", "b000000003"],
        "quote": "One\n\nTwo",
        "in_place": False,
    }


# ---------------------------------------------------------------- who may


def test_somebody_elses_article_is_not_found(
    writer: Browser, writer2: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    url = comment_url(run, "comments")
    refused: list[Any] = [
        writer2.get(url),
        writer2.put(f"{url}/{FIRST}", json={"body": "Hijacked.", "quote": "x"}),
        writer2.delete(f"{url}/{FIRST}"),
        writer2.post(f"{url}/fix", json={"comment_ids": None}),
        writer2.delete(f"{url}/fix"),
        writer2.post(
            comment_url(run, "proposals", "decisions"),
            json={"decisions": [{"proposal_id": "p", "decision": "accepted"}]},
        ),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [
        (404, {"detail": "No such project."})
    ] * 6
    assert comment_status(run)["body"] == "Make this shorter."


def test_signing_in_is_needed(browser: Browser) -> None:
    response = browser.get("/projects/anything/comments")

    assert response.status_code == 401


@pytest.mark.parametrize(
    ("method", "tail", "body"),
    [
        ("PUT", f"comments/{FIRST}", {"body": "x", "quote": "y"}),
        ("DELETE", f"comments/{FIRST}", None),
        ("POST", "comments/fix", {"comment_ids": None}),
        ("DELETE", "comments/fix", None),
        ("POST", "proposals/decisions", {"decisions": []}),
    ],
)
def test_a_change_without_the_forgery_token_is_refused_and_changes_nothing(
    writer: Browser, runtime: Runtime, method: str, tail: str, body: dict[str, Any] | None
) -> None:
    run = _article(writer, runtime)
    put(run)
    writer.csrf_token()

    response = writer.http.request(method, comment_url(run, *tail.split("/")), json=body)

    assert (response.status_code, response.json()) == (403, {"detail": MISSING_TOKEN})
    assert comment_status(run)["body"] == "Make this shorter."
    assert CSRF_HEADER not in response.request.headers


def test_a_malformed_body_is_a_422_that_does_not_echo_it(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)

    response = writer.put(comment_url(run, "comments", FIRST), json={"body": 7})

    assert response.status_code == 422
    assert "detail" in response.json() and "7" not in response.text.replace("body", "")
