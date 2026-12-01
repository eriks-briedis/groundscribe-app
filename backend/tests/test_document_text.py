"""Blocks, plain text, titles, word counts and UTF-16 offsets."""

from __future__ import annotations

import random
from dataclasses import asdict
from typing import Any

import pytest

from document_helpers import CASES, cell_id, doc, fixture_document, heading, paragraph, table
from groundscribe.document import (
    Block,
    blocks,
    canonical_bytes,
    parse,
    plain_text,
    sibling_runs,
    table_nodes,
    table_texts,
    title_of,
    word_count,
)
from groundscribe.document.text import TITLE_FROM_TEXT_CHARS, TITLE_MAX_CHARS, count_words
from groundscribe.document.utf16 import string_index, utf16_length, utf16_offset, utf16_slice

#: One character from each width class: ASCII, two- and three-byte, and astral.
ALPHABET = "a é€ \n😀𐍈"


def _random_text(rng: random.Random) -> str:
    return "".join(rng.choice(ALPHABET) for _ in range(rng.randrange(0, 40)))


@pytest.mark.parametrize("name", sorted(CASES))
def test_blocks_are_the_text_blocks_in_order_with_the_editors_plain_text(name: str) -> None:
    found = [asdict(block) for block in blocks(fixture_document(name))]

    assert found == CASES[name]["expected"]["blocks"]


@pytest.mark.parametrize("name", sorted(CASES))
def test_title_and_word_count_match_the_fixture(name: str) -> None:
    expected = CASES[name]["expected"]

    assert title_of(fixture_document(name)) == expected["title"]
    assert word_count(fixture_document(name)) == expected["wordCount"]


def test_a_hard_break_is_one_newline_and_marks_add_nothing() -> None:
    (_, body, *_) = blocks(fixture_document("every-node-and-mark"))

    assert body == Block(
        id="para000001",
        type="paragraph",
        depth=0,
        text="We moved the suite to the new index, see the docs and run()\n6 of 10 tests passed.",
    )


def test_plain_text_is_the_blocks_separated_by_a_blank_line() -> None:
    document = doc(heading(1, "Title"), paragraph(2), paragraph(3, "Body"))

    assert plain_text(document) == "Title\n\n\n\nBody"


def test_the_title_is_the_first_level_one_heading_with_text() -> None:
    document = doc(
        paragraph(1, "An opening line"),
        heading(2, "A section", level=2),
        {**heading(3, "unused"), "content": []},
        heading(4, "  The   real\ttitle "),
        heading(5, "A later title"),
    )

    assert title_of(document) == "The real title"


def test_a_long_heading_is_cut_to_the_longest_title() -> None:
    title = title_of(doc(heading(1, "word " * 100)))

    assert len(title) <= TITLE_MAX_CHARS
    assert title.endswith("word…")


def test_an_opening_without_spaces_is_cut_mid_word() -> None:
    title = title_of(doc(paragraph(1, "x" * 200)))

    assert title == "x" * (TITLE_FROM_TEXT_CHARS - 1) + "…"


def test_a_document_with_no_text_is_untitled() -> None:
    assert title_of(doc(paragraph(1), {"type": "horizontalRule"})) == "Untitled"


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", 0),
        ("   \n\t ", 0),
        ("one", 1),
        ("6 of 10 tests passed.", 5),
        ("well-known, isn't it?", 3),
        ("a — b", 2),
        ("line one\nline two", 4),
        ("naïve café", 2),
    ],
)
def test_a_word_is_a_run_of_non_whitespace_with_a_letter_or_digit(text: str, words: int) -> None:
    assert count_words(text) == words


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_canonical_form_reads_back_as_the_same_document(name: str) -> None:
    document = fixture_document(name)

    assert parse(canonical_bytes(document)) == document


def test_the_canonical_form_ignores_key_order_and_keeps_text_readable() -> None:
    one = {"type": "doc", "content": [{"type": "paragraph", "attrs": {"id": "b000000001"}}]}
    other = {"content": [{"attrs": {"id": "b000000001"}, "type": "paragraph"}], "type": "doc"}

    assert canonical_bytes(one) == canonical_bytes(other)
    assert "é😀".encode() in canonical_bytes(doc(paragraph(1, "é😀")))


# ---------------------------------------------------------------- UTF-16


def test_an_astral_character_is_two_code_units() -> None:
    text = "a😀b𐍈"

    assert (len(text), utf16_length(text)) == (4, 6)
    assert [utf16_offset(text, index) for index in range(5)] == [0, 1, 3, 4, 6]
    assert [string_index(text, offset) for offset in (0, 1, 3, 4, 6)] == [0, 1, 2, 3, 4]
    assert utf16_slice(text, 1, 3) == "😀"


@pytest.mark.parametrize("offset", [2, 5])
def test_an_offset_inside_a_surrogate_pair_is_refused(offset: int) -> None:
    with pytest.raises(ValueError, match="inside a surrogate pair"):
        string_index("a😀b𐍈", offset)


@pytest.mark.parametrize("offset", [-1, 7])
def test_an_offset_outside_the_text_is_refused(offset: int) -> None:
    with pytest.raises(ValueError, match="outside the text"):
        string_index("a😀b𐍈", offset)


@pytest.mark.parametrize("index", [-1, 5])
def test_an_index_outside_the_text_is_refused(index: int) -> None:
    with pytest.raises(ValueError, match="outside the text"):
        utf16_offset("a😀b𐍈", index)


def test_offsets_agree_with_a_real_utf16_encoding_for_any_text() -> None:
    rng = random.Random(20260304)
    for _ in range(300):
        text = _random_text(rng)
        encoded = text.encode("utf-16-le")
        assert utf16_length(text) == len(encoded) // 2
        for index in range(len(text) + 1):
            offset = utf16_offset(text, index)
            assert encoded[: offset * 2].decode("utf-16-le") == text[:index]
            assert string_index(text, offset) == index


def _item(*children: dict[str, Any]) -> dict[str, Any]:
    return {"type": "listItem", "content": list(children)}


def test_blocks_that_follow_each_other_in_one_container_are_one_run() -> None:
    assert sibling_runs(doc(paragraph(1, "a"), paragraph(2, "b"), heading(3, "c"))) == [0, 0, 0]


def test_list_items_are_runs_of_their_own() -> None:
    document = doc(
        paragraph(1, "intro"),
        {"type": "bulletList", "content": [_item(paragraph(2, "a")), _item(paragraph(3, "b"))]},
        paragraph(4, "after"),
    )

    assert sibling_runs(document) == [0, 1, 2, 3]


def test_blocks_of_one_item_are_siblings_until_something_that_is_not_text_comes_between() -> None:
    nested = {"type": "bulletList", "content": [_item(paragraph(3, "inner"))]}
    document = doc(
        {
            "type": "bulletList",
            "content": [_item(paragraph(1, "a"), paragraph(2, "b"), nested, paragraph(4, "c"))],
        },
    )

    assert sibling_runs(document) == [0, 0, 2, 3]


def test_a_rule_between_two_paragraphs_separates_their_runs() -> None:
    document = doc(paragraph(1, "a"), {"type": "horizontalRule"}, paragraph(2, "b"))

    assert sibling_runs(document) == [0, 1]


def test_the_cells_of_a_table_are_text_blocks_in_the_order_of_its_rows() -> None:
    document = doc(
        paragraph(1, "Before"),
        table(1, ["Name", "Value"], ["a", "1"], ["b", ""]),
        paragraph(2, "After"),
    )

    assert blocks(document) == [
        Block(id=block_id, type=kind, text=value, depth=depth)
        for block_id, kind, value, depth in [
            ("b000000001", "paragraph", "Before", 0),
            (cell_id(1, 0, 0), "tableHeader", "Name", 2),
            (cell_id(1, 0, 1), "tableHeader", "Value", 2),
            (cell_id(1, 1, 0), "tableCell", "a", 2),
            (cell_id(1, 1, 1), "tableCell", "1", 2),
            (cell_id(1, 2, 0), "tableCell", "b", 2),
            (cell_id(1, 2, 1), "tableCell", "", 2),
            ("b000000002", "paragraph", "After", 0),
        ]
    ]
    assert word_count(document) == 7


def test_the_cells_of_a_row_are_adjacent_siblings_and_a_row_is_not_adjacent_to_the_next() -> None:
    document = doc(paragraph(1, "Before"), table(1, ["A", "B"], ["x", "y"]), paragraph(2, "After"))

    assert sibling_runs(document) == [0, 1, 1, 3, 3, 5]


def test_the_title_is_never_taken_from_the_cells_of_a_table() -> None:
    assert title_of(doc(table(1, ["Name"], ["a"]), paragraph(1, "The opening"))) == "The opening"
    assert title_of(doc(table(1, ["Name"], ["a"]))) == "Untitled"


def test_the_tables_are_the_top_level_table_nodes_and_their_text_is_by_row() -> None:
    first, second = table(1, ["A", "B"], ["x", "y"]), table(2, ["C"])
    document = doc(paragraph(1, "text"), first, second)

    assert table_nodes(document) == [first, second]
    assert table_texts(first) == [["A", "B"], ["x", "y"]]
    assert table_nodes(doc(paragraph(1, "text"))) == []
