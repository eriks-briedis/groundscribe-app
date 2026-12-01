"""The pieces of an annotation: every unbroken stretch of it, in document order."""

from __future__ import annotations

import pytest

from document_helpers import (
    CASES,
    cell_id,
    claim,
    comment,
    doc,
    fixture_document,
    paragraph,
    table,
    text,
)
from groundscribe.document import (
    Document,
    Piece,
    blocks,
    extract_annotations,
    extract_pieces,
)
from groundscribe.document.utf16 import utf16_slice


def _piece_text(document: Document, piece: Piece) -> str:
    block = next(block for block in blocks(document) if block.id == piece.block_id)
    return utf16_slice(block.text, piece.start, piece.end)


def test_a_mark_in_one_stretch_is_one_piece() -> None:
    document = doc(paragraph(1, "Lead ", text("marked", comment("m-1")), " tail"))

    assert extract_pieces(document, "comment") == {"m-1": [Piece("b000000001", 5, 11)]}


def test_formatting_inside_a_mark_does_not_break_a_piece() -> None:
    document = doc(
        paragraph(
            1,
            "Lead ",
            text("6 of ", comment("m-1")),
            text("10", {"type": "bold"}, comment("m-1")),
            text(" tests", {"type": "italic"}, comment("m-1")),
            " tail",
        )
    )

    assert extract_pieces(document, "comment") == {"m-1": [Piece("b000000001", 5, 18)]}


def test_text_without_the_mark_between_two_stretches_makes_two_pieces() -> None:
    document = doc(paragraph(1, text("one", comment("m-1")), " and ", text("two", comment("m-1"))))

    assert extract_pieces(document, "comment") == {
        "m-1": [Piece("b000000001", 0, 3), Piece("b000000001", 8, 11)]
    }


def test_a_mark_over_several_blocks_has_a_piece_in_each_in_document_order() -> None:
    document = doc(
        paragraph(1, "Before ", text("end", comment("m-1"))),
        paragraph(2, text("all of it", comment("m-1"))),
        paragraph(3, text("start", comment("m-1")), " after"),
    )

    assert extract_pieces(document, "comment") == {
        "m-1": [Piece("b000000001", 7, 10), Piece("b000000002", 0, 9), Piece("b000000003", 0, 5)]
    }


def test_two_blocks_are_never_joined_even_when_one_ends_where_the_next_begins() -> None:
    document = doc(
        paragraph(1, text("one", comment("m-1"))), paragraph(2, text("two", comment("m-1")))
    )

    assert len(extract_pieces(document, "comment")["m-1"]) == 2


def test_several_comments_may_cover_the_same_text() -> None:
    document = doc(paragraph(1, text("shared", comment("m-1"), comment("m-2")), " rest"))

    assert extract_pieces(document, "comment") == {
        "m-1": [Piece("b000000001", 0, 6)],
        "m-2": [Piece("b000000001", 0, 6)],
    }


def test_offsets_count_utf16_units_so_a_character_outside_the_basic_plane_is_two() -> None:
    document = doc(paragraph(1, "😀 ", text("𐍈x", comment("m-1")), "😀"))

    (piece,) = extract_pieces(document, "comment")["m-1"]

    assert (piece.start, piece.end) == (3, 6)
    assert _piece_text(document, piece) == "𐍈x"


def test_a_hard_break_inside_a_mark_is_part_of_the_piece() -> None:
    break_ = {"type": "hardBreak", "marks": [comment("m-1")]}
    document = doc(paragraph(1, text("a", comment("m-1")), break_, text("b", comment("m-1"))))

    assert extract_pieces(document, "comment") == {"m-1": [Piece("b000000001", 0, 3)]}


def test_claims_and_comments_are_read_apart() -> None:
    document = doc(paragraph(1, text("claimed", claim("c-1")), " ", text("said", comment("m-1"))))

    assert extract_pieces(document, "claim") == {"c-1": [Piece("b000000001", 0, 7)]}
    assert extract_pieces(document, "comment") == {"m-1": [Piece("b000000001", 8, 12)]}


def test_a_document_without_the_annotation_has_no_pieces() -> None:
    assert extract_pieces(doc(paragraph(1, "plain")), "comment") == {}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_first_piece_is_where_the_editor_places_the_annotation_and_all_make_its_text(
    name: str,
) -> None:
    document = fixture_document(name)
    for kind in ("claim", "comment"):
        pieces = extract_pieces(document, kind)
        for annotation in (a for a in extract_annotations(document) if a.kind == kind):
            held = pieces[annotation.id]
            assert held[0] == Piece(annotation.block_id, annotation.start, annotation.end)
            assert "".join(_piece_text(document, piece) for piece in held) == annotation.text


def test_a_comment_in_a_cell_is_placed_by_the_id_of_the_cell() -> None:
    document = doc(table(1, ["Suite", "Passed"], ["retrieval-v2", "6 of 10"]))
    document["content"][0]["content"][1]["content"][1]["content"] = [
        text("6", comment("m-1")),
        text(" of 10"),
    ]

    assert extract_pieces(document, "comment") == {"m-1": [Piece(cell_id(1, 1, 1), 0, 1)]}
    (annotation,) = extract_annotations(document)
    assert (annotation.block_id, annotation.text) == (cell_id(1, 1, 1), "6")


def test_a_comment_over_two_cells_is_a_piece_in_each() -> None:
    document = doc(table(1, ["A", "B"], ["x", "y"]))
    for cell in document["content"][0]["content"][1]["content"]:
        cell["content"] = [text(cell["content"][0]["text"], comment("m-1"))]

    assert extract_pieces(document, "comment")["m-1"] == [
        Piece(cell_id(1, 1, 0), 0, 1),
        Piece(cell_id(1, 1, 1), 0, 1),
    ]
