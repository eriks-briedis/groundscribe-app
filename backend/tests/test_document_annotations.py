"""Annotation extraction: the same answer the editor gives, on any document."""

from __future__ import annotations

import random
from typing import Any

import pytest

from document_helpers import CASES, claim, comment, doc, fixture_document, paragraph, text
from groundscribe.document import Annotation, Document, blocks, extract_annotations, validate
from groundscribe.document.utf16 import utf16_slice

ALPHABET = "ab 😀𐍈"


def _as_the_editor_names_it(annotation: Annotation) -> dict[str, Any]:
    return {
        "id": annotation.id,
        "kind": annotation.kind,
        "blockId": annotation.block_id,
        "start": annotation.start,
        "end": annotation.end,
        "text": annotation.text,
    }


@pytest.mark.parametrize("name", sorted(CASES))
def test_annotations_match_the_fixture(name: str) -> None:
    found = [_as_the_editor_names_it(a) for a in extract_annotations(fixture_document(name))]

    assert found == CASES[name]["expected"]["annotations"]


def test_a_mark_split_by_formatting_is_one_annotation() -> None:
    document = doc(
        paragraph(
            1,
            "Lead ",
            text("6 of ", claim("c-1")),
            text("10", {"type": "bold"}, claim("c-1")),
            " tail",
        )
    )

    assert extract_annotations(document) == [
        Annotation(id="c-1", kind="claim", block_id="b000000001", start=5, end=12, text="6 of 10")
    ]


def test_an_annotation_over_two_blocks_is_placed_by_its_part_in_the_first() -> None:
    document = doc(
        paragraph(1, "One ", text("end", comment("m-1"))),
        paragraph(2, text("start", comment("m-1")), " two"),
    )

    assert extract_annotations(document) == [
        Annotation(id="m-1", kind="comment", block_id="b000000001", start=4, end=7, text="endstart")
    ]


def test_an_interrupted_annotation_keeps_its_first_piece_and_all_its_text() -> None:
    document = doc(
        paragraph(1, text("a", claim("c")), "-", text("b", claim("c")), text("c", claim("c")))
    )

    assert extract_annotations(document) == [
        Annotation(id="c", kind="claim", block_id="b000000001", start=0, end=1, text="abc")
    ]


def test_offsets_count_utf16_code_units() -> None:
    document = doc(paragraph(1, "😀 ", text("𐍈!", claim("c"))))

    (found,) = extract_annotations(document)

    assert (found.start, found.end) == (3, 6)
    assert utf16_slice("😀 𐍈!", found.start, found.end) == "𐍈!"


def test_a_claim_and_a_comment_with_the_same_id_are_two_annotations() -> None:
    document = doc(paragraph(1, text("both", claim("same"), comment("same"))))

    assert [(a.kind, a.id) for a in extract_annotations(document)] == [
        ("claim", "same"),
        ("comment", "same"),
    ]


def _random_document(rng: random.Random) -> Document:
    """Paragraphs of short pieces, each piece under a random set of a few annotations."""
    paragraphs = []
    for number in range(rng.randrange(1, 5)):
        pieces: list[dict[str, Any]] = []
        for _ in range(rng.randrange(0, 7)):
            if rng.random() < 0.15:
                piece: dict[str, Any] = {"type": "hardBreak"}
            else:
                piece = text("".join(rng.choice(ALPHABET) for _ in range(rng.randrange(1, 5))))
            marks = [claim(rng.choice("xy"))] if rng.random() < 0.4 else []
            marks += [comment(name) for name in "pq" if rng.random() < 0.3]
            if marks:
                piece["marks"] = marks
            pieces.append(piece)
        paragraphs.append(paragraph(number, *pieces))
    return doc(*paragraphs)


def _marked_text(document: Document, kind: str, attribute: str, annotation_id: str) -> str:
    return "".join(
        node.get("text", "\n")
        for block in document["content"]
        for node in block.get("content", ())
        if any(
            mark["type"] == kind and mark["attrs"][attribute] == annotation_id
            for mark in node.get("marks", ())
        )
    )


def test_on_any_document_an_annotation_is_all_its_text_and_starts_where_it_says() -> None:
    rng = random.Random(20260304)
    for _ in range(300):
        document = validate(_random_document(rng))
        text_of = {block.id: block.text for block in blocks(document)}

        found = extract_annotations(document)

        assert len({(a.kind, a.id) for a in found}) == len(found)
        for annotation in found:
            attribute = "claimId" if annotation.kind == "claim" else "commentId"
            assert annotation.text == _marked_text(
                document, annotation.kind, attribute, annotation.id
            )
            first_piece = utf16_slice(
                text_of[annotation.block_id], annotation.start, annotation.end
            )
            assert first_piece and annotation.text.startswith(first_piece)
