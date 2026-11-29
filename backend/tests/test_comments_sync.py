"""Comments follow the document: a save detaches the ones whose text left and reattaches them."""

from __future__ import annotations

from sqlalchemy import select

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from document_helpers import comment, doc, paragraph, text
from editing_helpers import FIRST, SECOND, SENTENCE, comment_status, listing, marked, put
from groundscribe.app.runtime import Runtime
from groundscribe.comments.models import Comment

NO_MARKS = doc(paragraph(1, "Nothing is marked any more."))


def _rows(runtime: Runtime, project_id: str) -> dict[str, Comment]:
    with runtime.read_transaction() as session:
        return {
            row.id: row
            for row in session.scalars(select(Comment).where(Comment.project_id == project_id))
        }


def _restore(run: Article, ordinal: int) -> None:
    response = run.browser.post(
        f"/projects/{run.id}/revisions/{ordinal}/restore", json={"base_etag": run.etag}
    )
    assert response.status_code == 200, response.text
    run.etag = response.json()["etag"]


def test_a_comment_whose_mark_is_still_in_the_saved_document_stays_attached(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)

    run.save(marked(FIRST, sentence=SENTENCE.upper()), checkpoint=True)

    assert _rows(runtime, run.id)[FIRST].detached_at is None
    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]


def test_a_save_without_the_mark_detaches_the_comment_and_a_save_with_it_attaches_it_again(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)
    clock.advance(seconds=10)

    run.save(NO_MARKS, checkpoint=True)

    row = _rows(runtime, run.id)[FIRST]
    assert (row.detached_at, row.updated_at) == (clock(), clock())
    assert listing(run)["comments"] == []
    clock.advance(seconds=10)

    run.save(marked(FIRST), checkpoint=True)

    row = _rows(runtime, run.id)[FIRST]
    assert (row.detached_at, row.updated_at) == (None, clock())
    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]


def test_a_comment_keeps_its_words_and_status_while_it_is_detached(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run, body="Keep these words.")

    run.save(NO_MARKS, checkpoint=True)
    run.save(marked(FIRST), checkpoint=True)

    assert (comment_status(run)["body"], comment_status(run)["status"]) == (
        "Keep these words.",
        "pending",
    )


def test_restoring_an_earlier_version_reconciles_the_comments_too(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)
    run.save(NO_MARKS, checkpoint=True)
    assert listing(run)["comments"] == []

    _restore(run, 1)

    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]

    _restore(run, 2)

    assert listing(run)["comments"] == []


def test_a_mark_nobody_wrote_a_comment_for_makes_no_comment(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))

    run.save(marked(FIRST, SECOND), checkpoint=True)

    assert _rows(runtime, run.id) == {}


def test_a_save_reconciles_only_the_comments_of_its_own_article(
    writer: Browser, runtime: Runtime
) -> None:
    first = Article(writer, runtime, marked(FIRST))
    second = Article(writer, runtime, NO_MARKS)
    put(first)
    put(second)

    assert _rows(runtime, second.id)[FIRST].detached_at is None
    second.save(doc(paragraph(1, "Still nothing marked.")), checkpoint=True)

    assert _rows(runtime, second.id)[FIRST].detached_at is not None
    assert _rows(runtime, first.id)[FIRST].detached_at is None


def test_a_comment_in_a_part_of_a_mark_that_survives_formatting_stays_attached(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)

    run.save(
        doc(
            paragraph(
                1,
                text("Bold and ", {"type": "bold"}, comment(FIRST)),
                text("plain", comment(FIRST)),
            )
        ),
        checkpoint=True,
    )

    assert _rows(runtime, run.id)[FIRST].detached_at is None


def test_a_save_refused_for_a_conflict_reconciles_nothing(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)
    stale_etag = run.etag
    run.save(marked(FIRST, sentence="Changed."), checkpoint=True)

    refused = writer.put(
        f"/projects/{run.id}/document", json={"document": NO_MARKS, "base_etag": stale_etag}
    )

    assert refused.status_code == 409
    assert _rows(runtime, run.id)[FIRST].detached_at is None


def test_a_comment_made_after_the_save_that_holds_its_mark_is_attached(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))

    run.save(marked(FIRST, sentence="A later sentence"), checkpoint=True)
    put(run)

    assert [item["id"] for item in listing(run)["comments"]] == [FIRST]
