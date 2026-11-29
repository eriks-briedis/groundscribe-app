"""Notes on the whole article: comments with no selection, and the rules that set them apart."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from connection_helpers import saved
from document_helpers import doc, paragraph
from editing_helpers import (
    FIRST,
    SENTENCE,
    comment_url,
    edit_jobs,
    fix,
    listing,
    marked,
    put,
)
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.limits import MAX_BODY_CHARS, MAX_COMMENTS_PER_PROJECT
from groundscribe.comments.models import Comment
from revision_helpers import NOTE_ONE, NOTE_TWO, comment_rows, notes_of, put_note

NO_MARKS = doc(paragraph(1, "Nothing is marked any more."))


def _article(writer: Browser, runtime: Runtime) -> Article:
    return Article(writer, runtime, marked(FIRST))


# ---------------------------------------------------------------- making and listing


def test_a_note_on_the_whole_article_is_made_with_201_and_listed_with_its_scope(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    made = put_note(run, body="  Open with the result.  ")

    assert made.status_code == 201
    assert made.json()["scope"] == "article"
    assert (made.json()["body"], made.json()["quote"], made.json()["status"]) == (
        "Open with the result.",
        "",
        "pending",
    )
    assert [(item["id"], item["scope"]) for item in listing(run)["comments"]] == [
        (NOTE_ONE, "article")
    ]


def test_a_comment_without_a_scope_is_about_a_passage_as_every_comment_was(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    made = put(run)

    assert made.status_code == 201
    assert made.json()["scope"] == "selection"


@pytest.mark.parametrize("quote", [None, "", "   \n"])
def test_a_note_on_the_whole_article_may_leave_its_quote_out_or_empty(
    writer: Browser, runtime: Runtime, quote: str | None
) -> None:
    run = _article(writer, runtime)

    made = put_note(run) if quote is None else put_note(run, quote=quote)

    assert (made.status_code, made.json()["quote"]) == (201, "")


def test_a_note_on_the_whole_article_with_a_quote_is_refused_with_a_sentence(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    refused = put_note(run, quote=SENTENCE)

    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "A note on the whole article has no quoted text.", "field": "quote"},
    )
    assert listing(run)["comments"] == []


def test_a_note_on_the_whole_article_has_the_words_of_a_comment_and_no_more(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)

    empty = put_note(run, body="  ")
    long = put_note(run, body="x" * (MAX_BODY_CHARS + 1))
    at_the_limit = put_note(run, body="x" * MAX_BODY_CHARS)

    assert [r.status_code for r in (empty, long, at_the_limit)] == [422, 422, 201]
    assert empty.json()["field"] == long.json()["field"] == "body"


def test_notes_and_comments_are_listed_together_oldest_first(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    put_note(run, NOTE_ONE)
    clock.advance(seconds=1)
    put(run, FIRST)
    clock.advance(seconds=1)
    put_note(run, NOTE_TWO)

    assert [(item["id"], item["scope"]) for item in listing(run)["comments"]] == [
        (NOTE_ONE, "article"),
        (FIRST, "selection"),
        (NOTE_TWO, "article"),
    ]


# ---------------------------------------------------------------- changing


def test_the_words_of_a_note_are_changed_with_a_second_put_and_it_waits_again(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put_note(run, body="First words.")

    changed = put_note(run, body="Second words.")

    assert (changed.status_code, changed.json()["body"], changed.json()["status"]) == (
        200,
        "Second words.",
        "pending",
    )


def test_a_note_cannot_become_a_comment_on_a_passage_nor_the_reverse(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put_note(run, NOTE_ONE)
    put(run, FIRST)
    sentence = (
        "A note on the whole article cannot become a comment on a passage, or the reverse. "
        "Add a new one instead."
    )

    note_as_comment = put(run, NOTE_ONE, body="Other words.")
    comment_as_note = put_note(run, FIRST, body="Other words.")
    note_again = put_note(run, NOTE_ONE)

    assert [(r.status_code, r.json()) for r in (note_as_comment, comment_as_note)] == [
        (409, {"detail": sentence})
    ] * 2
    assert note_again.status_code == 200
    assert {item["id"]: item["body"] for item in listing(run)["comments"]} == {
        NOTE_ONE: "Put the reranker first.",
        FIRST: "Make this shorter.",
    }


def test_a_note_whose_revision_was_accepted_cannot_be_reworded(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put_note(run)
    with runtime.transaction() as session:
        session.get_one(Comment, (run.id, NOTE_ONE)).status = CommentStatus.APPLIED

    refused = put_note(run, body="New words.")

    assert (refused.status_code, refused.json()) == (
        409,
        {"detail": "The revision for this note was accepted. Add a new note instead."},
    )


def test_a_note_is_removed_and_a_second_removal_finds_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put_note(run)

    removed = writer.delete(comment_url(run, "comments", NOTE_ONE))
    again = writer.delete(comment_url(run, "comments", NOTE_ONE))

    assert (removed.status_code, removed.content) == (204, b"")
    assert (again.status_code, again.json()) == (404, {"detail": "No such comment."})
    assert comment_rows(runtime, run.id) == {}


# ---------------------------------------------------------------- the document does not hold them


def test_a_save_never_detaches_a_note_whatever_the_document_holds(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put(run)
    put_note(run)

    run.save(NO_MARKS, checkpoint=True)

    rows = comment_rows(runtime, run.id)
    assert (rows[NOTE_ONE].detached_at, rows[FIRST].detached_at is not None) == (None, True)
    assert [item["id"] for item in listing(run)["comments"]] == [NOTE_ONE]
    run.save(marked(FIRST), checkpoint=True)
    assert {item["id"] for item in listing(run)["comments"]} == {FIRST, NOTE_ONE}


def test_restoring_an_earlier_version_leaves_a_note_as_it_was(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    run.save(NO_MARKS, checkpoint=True)
    put_note(run)

    response = writer.post(f"/projects/{run.id}/revisions/1/restore", json={"base_etag": run.etag})

    assert response.status_code == 200
    assert comment_rows(runtime, run.id)[NOTE_ONE].detached_at is None
    assert [item["id"] for item in listing(run)["comments"]] == [NOTE_ONE]


# ---------------------------------------------------------------- limits


def test_notes_count_towards_the_comments_an_article_holds(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    with runtime.transaction() as session:
        for number in range(MAX_COMMENTS_PER_PROJECT):
            session.add(
                Comment(
                    project_id=run.id,
                    id=f"00000000-0000-4000-9000-{number:012d}",
                    body="Words.",
                    quote="",
                    scope=CommentScope.ARTICLE,
                    status=CommentStatus.PENDING,
                    created_at=runtime.clock(),
                    updated_at=runtime.clock(),
                )
            )

    refused = [put_note(run), put(run)]
    existing = put_note(run, "00000000-0000-4000-9000-000000000000", body="Changed words.")

    assert [(r.status_code, r.json()) for r in refused] == [
        (409, {"detail": "An article can hold 200 comments. Remove one to add another."})
    ] * 2
    assert existing.status_code == 200


# ---------------------------------------------------------------- edits never take them


def test_asking_for_edits_for_every_comment_leaves_the_notes_out(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    run = _article(writer, runtime)
    put_note(run, NOTE_ONE)
    put(run, FIRST)

    response = fix(run)

    assert response.status_code == 202
    (job,) = edit_jobs(runtime, run.id)
    assert job.payload == {"comment_ids": [FIRST]}


def test_a_note_alone_leaves_nothing_to_fix(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    run = _article(writer, runtime)
    put_note(run)

    response = fix(run)

    assert (response.status_code, response.json()) == (
        422,
        {"detail": "There are no pending comments."},
    )
    assert edit_jobs(runtime, run.id) == []


def test_naming_a_note_for_edits_is_refused_and_says_what_answers_it(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    run = _article(writer, runtime)
    put_note(run, NOTE_ONE)
    put(run, FIRST)

    response = fix(run, [FIRST, NOTE_ONE])

    assert (response.status_code, response.json()) == (
        422,
        {
            "detail": "A note on the whole article is answered by revising the article.",
            "field": "comment_ids",
        },
    )
    assert edit_jobs(runtime, run.id) == []


# ---------------------------------------------------------------- the run's own list


def test_the_comment_list_carries_the_scope_of_every_comment(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    put_note(run)
    put(run, FIRST)

    scopes: dict[str, Any] = {key: item["scope"] for key, item in notes_of(run).items()}

    assert scopes == {NOTE_ONE: "article", FIRST: "selection"}
