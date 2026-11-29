"""Edits for the passages the first version got wrong: lists, code, moved text, spaces at the edges.

Each test starts from a comment the way a writer makes it and runs the job against a scripted
model, so what is checked is what the writer would see.
"""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser
from checking_helpers import HookedClient, serve
from claim_helpers import Article
from document_helpers import comment as mark
from document_helpers import doc, heading, paragraph
from document_helpers import text as run
from editing_helpers import (
    FIRST,
    LAST,
    SENTENCE,
    THIRD,
    TITLE,
    answer,
    comment_status,
    commented,
    edit,
    listing,
    marked,
    proposal_rows,
    propose,
    put,
    script,
)
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus, ProposalStatus
from groundscribe.document import Document
from groundscribe.editing import material
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.protocol import LLMRequest

NO_CHANGE_SENTENCE = "The model proposed no change. Reword the comment and try again."


def _list(*items: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "bulletList",
        "content": [{"type": "listItem", "content": [item]} for item in items],
    }


def _code(number: int, *content: str | dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "codeBlock",
        "attrs": {"id": f"b{number:09d}", "language": None},
        "content": [run(part) if isinstance(part, str) else part for part in content],
    }


def _proposals(article: Article) -> list[dict[str, Any]]:
    return list(listing(article)["proposals"])


async def _started(writer: Browser, runtime: Runtime, document: Document) -> Article:
    return await commented(writer, runtime, document, FIRST)


# ---------------------------------------------------------------- finding 1: list items


def _two_items() -> Document:
    return doc(
        heading(1, TITLE),
        _list(
            paragraph(2, run("First point", mark(FIRST))), paragraph(3, run("Second", mark(FIRST)))
        ),
        paragraph(4, LAST),
    )


async def test_a_comment_across_list_items_is_answered_one_block_for_each_and_placed_in_place(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, _two_items())
    script(model, answer("One point."), answer("One point.\n\nTwo."))

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    (found,) = _proposals(article)
    assert found["target"] == {
        "kind": "blocks",
        "block_ids": ["b000000002", "b000000003"],
        "quote": "First point\n\nSecond",
        "in_place": True,
    }
    assert found["replacement"] == "One point.\n\nTwo."
    # The first answer had one block, was sent back with what was wrong, and the second was used.
    asked, again = [request.user_text() for request in model.received_requests]
    assert "exactly 2 Markdown blocks" in asked
    assert "exactly 2 blocks, one for each block" in again


async def test_a_comment_across_paragraphs_that_are_siblings_may_be_answered_with_any_blocks(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    document = doc(
        heading(1, TITLE),
        paragraph(2, run("One", mark(FIRST))),
        paragraph(3, run("Two", mark(FIRST))),
    )
    article = await _started(writer, check_runtime, document)
    script(model, answer("Just one."))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert found["target"]["in_place"] is False
    assert found["replacement"] == "Just one."


async def test_a_paragraph_and_the_list_after_it_are_in_place_too(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    document = doc(
        paragraph(1, run("Intro", mark(FIRST))),
        _list(paragraph(2, run("Item", mark(FIRST)))),
    )
    article = await _started(writer, check_runtime, document)
    script(model, answer("Opening.\n\nPoint."))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert found["target"]["in_place"] is True


async def test_a_list_changed_to_paragraphs_during_the_call_is_out_of_date(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, _two_items())
    flat = doc(
        heading(1, TITLE),
        paragraph(2, run("First point", mark(FIRST))),
        paragraph(3, run("Second", mark(FIRST))),
        paragraph(4, LAST),
    )
    saved: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not saved:
            saved.append(True)
            article.save(flat, checkpoint=True)

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer("One point.\n\nTwo."))

    job = await edit(check_runtime, article)

    assert job.result["stale"] == 1


# ---------------------------------------------------------------- finding 4: text moved


async def test_words_added_earlier_in_the_paragraph_during_the_call_move_the_edit_with_the_text(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    typed = doc(
        heading(1, TITLE),
        paragraph(
            2, "Intro, and a few words more. ", run(SENTENCE, mark(FIRST)), ". Closing words."
        ),
        paragraph(3, LAST),
    )
    saved: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not saved:
            saved.append(True)
            article.save(typed, checkpoint=True)

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer("6 of 10 passed"))

    job = await edit(check_runtime, article)

    assert (job.result["proposed"], job.result["stale"]) == (1, 0)
    (found,) = _proposals(article)
    start = len("Intro, and a few words more. ")
    assert (found["status"], found["target"]["start"], found["target"]["end"]) == (
        "pending",
        start,
        start + len(SENTENCE),
    )
    assert comment_status(article)["status"] == "proposed"


async def test_a_passage_edited_during_the_call_is_still_out_of_date(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    edited = marked(FIRST, sentence="We ran the suite and 7 of 10 tests passed")
    saved: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not saved:
            saved.append(True)
            article.save(edited, checkpoint=True)

    client = HookedClient(hook)
    serve(monkeypatch, client)
    script(client, answer("6 of 10 passed"))

    job = await edit(check_runtime, article)

    assert (job.result["proposed"], job.result["stale"]) == (0, 1)


# ---------------------------------------------------------------- finding 5: code


def _in_code() -> Document:
    return doc(
        heading(1, TITLE),
        _code(2, "x = 1\n", run("y = 2", mark(FIRST))),
    )


async def test_a_comment_in_a_code_block_is_answered_with_raw_text_whatever_it_holds(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, _in_code())
    script(model, answer("y = 3\n\n# a comment\n- not a list"))

    job = await edit(check_runtime, article)

    assert job.result["proposed"] == 1
    (found,) = _proposals(article)
    assert found["target"] == {
        "kind": "range",
        "block_id": "b000000002",
        "start": 6,
        "end": 11,
        "quote": "y = 2",
        "code": True,
    }
    assert (found["original"], found["replacement"]) == (
        "y = 2",
        "y = 3\n\n# a comment\n- not a list",
    )
    (request,) = model.received_requests
    assert "part of a code block" in request.user_text()


async def test_code_is_compared_exactly_so_a_change_of_indentation_is_a_change(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, _in_code())
    script(model, answer("y  =  2"))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert found["replacement"] == "y  =  2"


async def test_code_that_is_the_same_is_no_change(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, _in_code())
    script(model, answer("y = 2"))

    job = await edit(check_runtime, article)

    assert (job.result["proposed"], job.result["failed"]) == (0, 1)


# ---------------------------------------------------------------- the spaces at the edges


def _with_a_trailing_space() -> Document:
    return doc(
        heading(1, TITLE),
        paragraph(2, "The ", run("black cat ", mark(FIRST)), "sat."),
    )


@pytest.mark.parametrize("scripted", ["white cat", "white cat ", "white cat  \n"])
async def test_the_spaces_at_the_edges_of_a_range_stay_as_the_writer_left_them(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, scripted: str
) -> None:
    article = await _started(writer, check_runtime, _with_a_trailing_space())
    script(model, answer(scripted))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    # Literal spaces, which the web app keeps at the edge of a range where its parser would trim.
    assert (found["original"], found["replacement"]) == ("black cat ", "white cat ")
    assert found["target"]["quote"] == "black cat "
    (request,) = model.received_requests
    assert "<scope>\nblack cat\n</scope>" in request.user_text()
    assert "&#x20;" not in request.user_text()


async def test_deleting_a_range_deletes_its_spaces_too(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, _with_a_trailing_space())
    script(model, answer(""))

    await edit(check_runtime, article)

    (found,) = _proposals(article)
    assert found["replacement"] == ""


# ---------------------------------------------------------------- finding 7: stale ones retired


async def test_a_run_retires_the_out_of_date_edit_an_earlier_run_left_for_the_comment(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    propose(
        check_runtime,
        article,
        FIRST,
        status=ProposalStatus.STALE,
        comment_status=CommentStatus.PENDING,
    )
    script(model, answer("6 of 10 passed"))

    await edit(check_runtime, article)

    rows = proposal_rows(check_runtime)
    assert rows.pop("proposal0001") is ProposalStatus.REJECTED
    assert list(rows.values()) == [ProposalStatus.PENDING]


# ---------------------------------------------------------------- C5: the model's own words


async def test_a_change_the_model_declines_to_make_says_its_reason_when_it_gave_one(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    script(model, answer(SENTENCE, "It is already as short as the figures allow."))

    await edit(check_runtime, article)

    assert comment_status(article)["error"] == (
        "The model proposed no change: It is already as short as the figures allow."
    )


async def test_a_change_the_model_declines_to_make_without_a_reason_says_the_fixed_sentence(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    script(model, answer(SENTENCE, None))

    await edit(check_runtime, article)

    assert comment_status(article)["error"] == NO_CHANGE_SENTENCE


# ---------------------------------------------------------------- finding 17: counts


async def test_a_comment_reworded_while_the_model_failed_is_skipped_and_not_failed(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))
    reworded: list[bool] = []

    def hook(request: LLMRequest) -> None:
        if not reworded:
            reworded.append(True)
            assert put(article, FIRST, "Different words.").status_code == 200

    client = HookedClient(hook)
    serve(monkeypatch, client)
    for _ in range(3):
        client.script_text("propose_edits", "this is not json")

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 0, "failed": 0, "skipped": 1, "stale": 0}
    assert comment_status(article)["error"] is None


async def test_a_run_ends_with_every_count_that_it_has(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    document = doc(
        heading(1, TITLE),
        paragraph(2, "Intro. ", run(SENTENCE, mark(FIRST)), ". Closing words."),
        paragraph(3, run(LAST, mark(THIRD))),
    )
    article = await commented(writer, check_runtime, document, FIRST, THIRD)
    script(model, answer("6 of 10 passed"), answer(LAST))

    job = await edit(check_runtime, article)

    assert job.result == {"proposed": 1, "failed": 1, "skipped": 0, "stale": 0}
    last = listing(article)["run"]["last"]
    assert (last["proposed"], last["failed"], last["skipped"], last["stale"]) == (1, 1, 0, 0)


# ---------------------------------------------------------------- finding 16: budgets


async def test_comments_that_say_too_much_together_are_told_so_and_the_model_is_not_asked(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(material, "MAX_INSTRUCTIONS_CHARS", 10)
    article = await _started(writer, check_runtime, marked(FIRST))

    job = await edit(check_runtime, article)

    assert job.result["failed"] == 1
    assert comment_status(article)["error"] == (
        "The comments on this text say too much to answer together. Shorten or remove some of them."
    )
    assert model.received_requests == ()


async def test_a_block_that_holds_the_passage_and_is_over_the_article_budget_is_too_long(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(material, "MAX_ARTICLE_CHARS", 30)
    article = await _started(writer, check_runtime, marked(FIRST))

    await edit(check_runtime, article)

    assert comment_status(article)["error"].startswith("The commented text is too long")
    assert model.received_requests == ()


# ---------------------------------------------------------------- finding 14: whatever breaks


async def test_a_fault_before_the_model_is_asked_tells_the_writer_to_try_again(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    article = await _started(writer, check_runtime, marked(FIRST))

    def fall_over(*_args: object) -> None:
        raise RuntimeError("a private detail")

    monkeypatch.setattr("groundscribe.editing.job.locate", fall_over)

    job = await edit(check_runtime, article)

    sentence = "The edits stopped because of an unexpected error. Try again."
    assert job.error_message == sentence
    assert listing(article)["run"]["last"]["error"] == sentence
