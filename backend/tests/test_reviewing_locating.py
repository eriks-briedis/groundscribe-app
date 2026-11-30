"""Finding the passage a note quotes: exactly, then as the model reads it, within one block."""

from __future__ import annotations

from document_helpers import doc, heading, paragraph
from groundscribe.document import blocks
from groundscribe.reviewing.locating import locate

#: A space that does not break a line, which a model writes as an ordinary one.
NBSP = chr(0xA0)
CODE = {
    "type": "codeBlock",
    "attrs": {"id": "b000000009"},
    "content": [{"type": "text", "text": "retrieve(query, k=5)"}],
}
ARTICLE = blocks(
    doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(2, "We ran the suite and 6 of 10 tests passed. It's the “old” index."),
        paragraph(3, f"The reranker was on.\nIt was on for{NBSP}every run, and on."),
        paragraph(4, "The reranker was on."),
        paragraph(5, "A 😀 first, then the tests passed."),
        CODE,
    )
)


def test_a_quote_is_found_where_it_is_and_the_target_says_where() -> None:
    target = locate(ARTICLE, "6 of 10 tests passed")

    assert target == {
        "kind": "range",
        "block_id": "b000000002",
        "start": 21,
        "end": 41,
        "quote": "6 of 10 tests passed",
        "code": False,
    }


def test_a_quote_found_more_than_once_is_taken_where_it_comes_first() -> None:
    target = locate(ARTICLE, "The reranker was on.")

    assert target is not None
    assert (target["block_id"], target["start"]) == ("b000000003", 0)


def test_the_spaces_around_a_quote_are_not_part_of_it() -> None:
    target = locate(ARTICLE, "  6 of 10 tests passed \n")

    assert target is not None and target["quote"] == "6 of 10 tests passed"


def test_a_quote_with_plain_quotation_marks_is_found_in_curly_ones() -> None:
    target = locate(ARTICLE, 'It\'s the "old" index.')

    assert target is not None
    assert target["quote"] == "It's the “old” index."
    assert (target["start"], target["end"]) == (43, 64)


def test_a_quote_whose_whitespace_differs_is_found_and_keeps_the_articles_own() -> None:
    target = locate(ARTICLE, "The reranker was on. It was on for every run")

    assert target is not None
    assert target["quote"] == f"The reranker was on.\nIt was on for{NBSP}every run"


def test_the_marks_markdown_writes_around_words_are_left_out_on_both_sides() -> None:
    target = locate(ARTICLE, "We ran the **suite** and `6 of 10` tests passed.")

    assert target is not None
    assert target["quote"] == "We ran the suite and 6 of 10 tests passed."


def test_offsets_count_utf16_units() -> None:
    target = locate(ARTICLE, "then the tests passed")

    assert target is not None
    assert (target["start"], target["end"]) == (12, 33)
    assert target["quote"] == "then the tests passed"


def test_a_quote_inside_a_code_block_says_so() -> None:
    target = locate(ARTICLE, "retrieve(query, k=5)")

    assert target is not None and target["code"] is True


def test_a_quote_that_spans_two_blocks_is_not_found() -> None:
    assert locate(ARTICLE, "tests passed. It's the “old” index. The reranker was on.") is None


def test_a_quote_the_article_does_not_hold_is_not_found() -> None:
    assert locate(ARTICLE, "The latency was under 200 ms") is None


def test_a_quote_of_nothing_is_not_found() -> None:
    assert locate(ARTICLE, "") is None
    assert locate(ARTICLE, "  ") is None
    assert locate(ARTICLE, "**") is None
