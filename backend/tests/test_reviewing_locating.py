"""Finding the passage a note quotes: exactly, then as the model reads it, within one block."""

from __future__ import annotations

from typing import Any

from document_helpers import cell_id, doc, heading, paragraph, table, text
from groundscribe.document import Document, blocks
from groundscribe.document.markdown import document_markdown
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


ITALIC = {"type": "italic"}
BOLD = {"type": "bold"}
CODE_MARK = {"type": "code"}


def link(href: str) -> dict[str, Any]:
    return {"type": "link", "attrs": {"href": href}}


#: What the exporter writes of marked text, which is what the model is shown and quotes from.
MARKED = doc(
    paragraph(1, "and a_b ", text("em", ITALIC), " and ", text("strong", BOLD), " words"),
    paragraph(2, "for 5 * 3 and a_b and [brackets] here"),
    paragraph(
        3,
        "See the ",
        text("release notes", link("https://example.org/x")),
        " for details, and ",
        text("a link in bold", link("https://example.org/a_(b)"), BOLD),
        ".",
    ),
    paragraph(4, "line one", {"type": "hardBreak"}, text("bold start", BOLD), " then more"),
    paragraph(
        5,
        "Call ",
        text("retrieve(query, k=5)", CODE_MARK),
        " once; ",
        text("snake_case", CODE_MARK),
        ".",
    ),
    paragraph(6, "Price: $5 & 1 &amp; more <tag> and snake_case_name"),
    paragraph(7, "Ship it now."),
)


def found(document: Document, written: str) -> str | None:
    """What of the article the quote is found as: a stretch of the exporter's Markdown."""
    assert written in document_markdown(document)
    target = locate(blocks(document), written)
    return None if target is None else target["quote"]


def test_a_quote_with_the_emphasis_the_exporter_writes_is_found_in_the_plain_text() -> None:
    assert found(MARKED, "and a_b _em_ and **strong** words") == "and a_b em and strong words"
    assert found(MARKED, "a_b _em_") == "a_b em"


def test_a_quote_with_escaped_characters_is_found_as_they_read() -> None:
    assert found(MARKED, r"for 5 \* 3 and") == "for 5 * 3 and"
    assert found(MARKED, r"\[brackets\] here") == "[brackets] here"
    assert found(MARKED, r"a_b and \[brackets\]") == "a_b and [brackets]"
    assert found(MARKED, r"1 \&amp; more \<tag>") == "1 &amp; more <tag>"


def test_a_quote_the_model_wrote_with_escapes_and_emphasis_together_is_found() -> None:
    assert locate(blocks(MARKED), r"and a\_b *em*") is not None
    assert locate(blocks(MARKED), r"and a\_b *em*") == locate(blocks(MARKED), "and a_b em")


def test_a_link_is_read_as_its_text() -> None:
    assert (
        found(MARKED, "See the [release notes](https://example.org/x) for")
        == "See the release notes for"
    )
    assert found(MARKED, r"[**a link in bold**](https://example.org/a_\(b\)).") == "a link in bold."


def test_a_hard_break_followed_by_emphasis_is_a_line_break_in_the_text() -> None:
    target = locate(blocks(MARKED), "line one\\\n**bold start** then")

    assert target is not None
    assert target["quote"] == "line one\nbold start then"


def test_inline_code_is_read_as_its_text() -> None:
    assert (
        found(MARKED, "Call `retrieve(query, k=5)` once; `snake_case`.")
        == "Call retrieve(query, k=5) once; snake_case."
    )


def test_a_character_reference_is_the_character() -> None:
    assert locate(blocks(MARKED), "Ship&#x20;it&#32;now.") is not None


def test_the_mark_of_a_heading_a_list_item_or_a_quotation_is_left_out() -> None:
    assert found(MARKED, "Ship it now.") == "Ship it now."
    for written in ("- Ship it now.", "1. Ship it now.", "> Ship it now.", "* Ship it now."):
        target = locate(blocks(MARKED), written)
        assert target is not None and target["quote"] == "Ship it now."
    document = doc(heading(1, "Notes on a failed eval"))
    target = locate(blocks(document), "## Notes on a failed eval")
    assert target is not None and target["quote"] == "Notes on a failed eval"


def test_an_underscore_between_letters_is_a_letter_of_the_word() -> None:
    assert found(MARKED, "and snake_case_name") == "and snake_case_name"
    assert locate(blocks(MARKED), "snakecasename") is None
    assert locate(blocks(MARKED), "snake case name") is None


def test_the_offsets_after_markdown_was_read_away_count_utf16_units() -> None:
    document = doc(paragraph(1, "A 😀 and ", text("em", ITALIC), " here"))

    target = locate(blocks(document), "and _em_ here")

    assert target is not None
    assert (target["start"], target["end"]) == (5, 16)
    assert target["quote"] == "and em here"


def test_a_quote_inside_one_cell_of_a_table_is_found_there() -> None:
    document = doc(
        paragraph(1, "Results follow."), table(1, ["Suite", "Notes"], ["v2", "reranker off"])
    )

    target = locate(blocks(document), "reranker off")

    assert target == {
        "kind": "range",
        "block_id": cell_id(1, 1, 1),
        "start": 0,
        "end": 12,
        "quote": "reranker off",
        "code": False,
    }


def test_a_quote_that_runs_through_two_cells_is_in_no_one_block() -> None:
    document = doc(table(1, ["Suite", "Notes"], ["v2", "reranker off"]))

    assert locate(blocks(document), "| v2 | reranker off |") is None
