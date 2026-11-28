"""Reading Word files: headings, lists, paragraphs, table rows, and files that are not safe."""

from __future__ import annotations

import pytest
from docx.document import Document as WordDocument

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.docx import NOT_A_DOCX, TOO_LARGE_UNPACKED, extract_docx
from groundscribe.sources.formats import EMPTY, extract
from source_helpers import assert_located, docx, zipped


def _old_draft(document: WordDocument) -> None:
    document.add_heading("Retrieval write-up", level=1)
    document.add_paragraph("Suite: retrieval-v2. 6 of 10 tests passed.")
    document.add_paragraph("")
    document.add_heading("Failures", level=2)
    document.add_paragraph("Q3, Q5, Q8 and Q9.", style="List Bullet")
    document.add_paragraph("All four are multi-hop.", style="List Number")
    table = document.add_table(rows=3, cols=2)
    for row, cells in zip(table.rows, [("test", "passed"), ("Q1", "yes"), ("", "")], strict=True):
        for cell, text in zip(row.cells, cells, strict=True):
            cell.text = text
    document.add_paragraph("Reranker was on.")


def test_blocks_are_read_in_order_with_headings_and_list_items_written_as_markdown() -> None:
    extraction = extract_docx(docx(_old_draft))

    assert extraction.locator_kind is LocatorKind.PARAGRAPH
    assert [(s.kind, s.text, s.locator) for s in extraction.segments] == [
        (SegmentKind.HEADING, "# Retrieval write-up", {"paragraph": 1}),
        (SegmentKind.PARAGRAPH, "Suite: retrieval-v2. 6 of 10 tests passed.", {"paragraph": 2}),
        (SegmentKind.HEADING, "## Failures", {"paragraph": 3}),
        (SegmentKind.LIST, "- Q3, Q5, Q8 and Q9.", {"paragraph": 4}),
        (SegmentKind.LIST, "- All four are multi-hop.", {"paragraph": 5}),
        (SegmentKind.PARAGRAPH, "test | passed", {"paragraph": 6}),
        (SegmentKind.PARAGRAPH, "Q1 | yes", {"paragraph": 7}),
        (SegmentKind.PARAGRAPH, "Reranker was on.", {"paragraph": 8}),
    ]
    assert_located(extraction)


def test_the_text_is_the_segments_joined_by_a_blank_line() -> None:
    extraction = extract_docx(
        docx(lambda document: [document.add_paragraph("One."), document.add_paragraph("Two.")])
    )

    assert extraction.text == "One.\n\nTwo."
    assert extraction.note is None


def test_a_document_of_empty_paragraphs_is_empty() -> None:
    with pytest.raises(Unreadable, match=EMPTY):
        extract("old-draft.docx", docx(lambda document: document.add_paragraph("  ")))


def test_a_file_named_docx_that_is_not_a_zip_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_A_DOCX):
        extract("old-draft.docx", b"Suite: retrieval-v2.")


def test_a_zip_without_a_word_document_in_it_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_A_DOCX):
        extract("old-draft.docx", zipped({"notes.txt": b"Suite: retrieval-v2."}))


def test_a_member_that_unpacks_to_far_more_than_it_takes_is_refused_as_a_bomb() -> None:
    bomb = zipped({"word/document.xml": b"\x00" * 5_000_000})

    with pytest.raises(Unreadable, match=TOO_LARGE_UNPACKED):
        extract("old-draft.docx", bomb)


def test_a_package_that_unpacks_to_more_than_the_limit_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("groundscribe.sources.extract.docx.MAX_DOCX_UNPACKED_BYTES", 1000)

    with pytest.raises(Unreadable, match=TOO_LARGE_UNPACKED):
        extract_docx(docx(lambda document: document.add_paragraph("Suite: retrieval-v2.")))
