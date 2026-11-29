"""Reading Word files: headings, lists, paragraphs, table rows, and files that are not safe."""

from __future__ import annotations

import itertools

import pytest
from docx.document import Document as WordDocument

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import TOO_SLOW, Deadline
from groundscribe.sources.extract.docx import (
    DAMAGED_DOCX,
    NOT_A_DOCX,
    TOO_LARGE_UNPACKED,
    extract_docx,
)
from groundscribe.sources.formats import EMPTY, extract
from source_helpers import assert_located, docx, docx_body, zipped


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


def test_reading_stops_between_paragraphs_when_the_time_is_up() -> None:
    seconds = itertools.count()
    deadline = Deadline(3, clock=lambda: float(next(seconds)))

    def many(document: WordDocument) -> None:
        for number in range(20):
            document.add_paragraph(f"Paragraph {number} of the write-up.")

    with pytest.raises(Unreadable, match=TOO_SLOW):
        extract_docx(docx(many), deadline=deadline)


# ---------------------------------------------------------------- what Word and other writers make


def _paragraphs(extraction: object) -> list[tuple[str, str]]:
    return [(s.kind.value, s.text) for s in extraction.segments]  # type: ignore[attr-defined]


def _p(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def _r(text: str) -> str:
    """A run that keeps the spaces at its ends."""
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def test_a_document_that_python_docx_writes_with_every_kind_of_block_is_read() -> None:
    def everything(document: WordDocument) -> None:
        document.add_heading("Report", level=0)
        document.add_heading("Method", level=1)
        document.add_paragraph("We ran the suite.")
        document.add_paragraph("first", style="List Bullet")
        document.add_paragraph("second", style="List Number")
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "6"
        table.cell(0, 1).text = "10"

    extraction = extract("report.docx", docx(everything))

    assert _paragraphs(extraction) == [
        ("paragraph", "Report"),
        ("heading", "# Method"),
        ("paragraph", "We ran the suite."),
        ("list", "- first"),
        ("list", "- second"),
        ("paragraph", "6 | 10"),
    ]
    assert_located(extraction)


def test_a_document_with_nothing_in_it_is_empty_and_not_a_fault() -> None:
    with pytest.raises(Unreadable, match=EMPTY):
        extract("report.docx", docx(lambda document: None))


def test_text_that_is_only_in_a_table_is_read() -> None:
    def only_a_table(document: WordDocument) -> None:
        table = document.add_table(rows=2, cols=2)
        for row, cells in zip(table.rows, [("suite", "passed"), ("v2", "6")], strict=True):
            for cell, text in zip(row.cells, cells, strict=True):
                cell.text = text

    extraction = extract("results.docx", docx(only_a_table))

    assert _paragraphs(extraction) == [("paragraph", "suite | passed"), ("paragraph", "v2 | 6")]


def test_a_merged_cell_is_read_once() -> None:
    def merged(document: WordDocument) -> None:
        table = document.add_table(rows=2, cols=3)
        table.cell(0, 0).merge(table.cell(0, 1)).text = "Results"
        table.cell(0, 2).text = "Notes"
        for column, text in enumerate(["v1", "v2", "none"]):
            table.cell(1, column).text = text

    extraction = extract("results.docx", docx(merged))

    assert _paragraphs(extraction) == [
        ("paragraph", "Results | Notes"),
        ("paragraph", "v1 | v2 | none"),
    ]


def test_a_table_inside_a_cell_is_read_with_the_cell() -> None:
    def nested(document: WordDocument) -> None:
        table = document.add_table(rows=1, cols=2)
        table.cell(0, 0).text = "Run 1"
        inner = table.cell(0, 1).add_table(rows=1, cols=2)
        inner.cell(0, 0).text = "6"
        inner.cell(0, 1).text = "10"

    extraction = extract("results.docx", docx(nested))

    assert _paragraphs(extraction) == [("paragraph", "Run 1 | 6 | 10")]


def test_text_a_writer_inserted_with_changes_tracked_is_read_and_text_they_deleted_is_not() -> None:
    body = (
        f"<w:p>{_r('Six ')}"
        f'<w:ins w:id="1" w:author="Writer">{_r("of ten ")}</w:ins>'
        '<w:del w:id="2" w:author="Writer"><w:r><w:delText>nine </w:delText></w:r></w:del>'
        "<w:r><w:t>tests passed.</w:t></w:r></w:p>"
    )

    extraction = extract("notes.docx", docx_body(body))

    assert _paragraphs(extraction) == [("paragraph", "Six of ten tests passed.")]


def test_blocks_inside_a_content_control_are_read_in_place() -> None:
    inside = _p("Inside a control.") + _p("And another.")
    body = _p("Before.") + f"<w:sdt><w:sdtContent>{inside}</w:sdtContent></w:sdt>" + _p("After.")

    extraction = extract("notes.docx", docx_body(body))

    assert [text for _, text in _paragraphs(extraction)] == [
        "Before.",
        "Inside a control.",
        "And another.",
        "After.",
    ]


def test_text_inside_a_link_a_field_and_an_inline_content_control_is_read() -> None:
    body = (
        f"<w:p>{_r('See ')}"
        f'<w:hyperlink w:anchor="results">{_r("the results ")}</w:hyperlink>'
        f'<w:fldSimple w:instr="PAGE">{_r("on page 7 ")}</w:fldSimple>'
        f"<w:sdt><w:sdtContent>{_r('(final)')}</w:sdtContent></w:sdt></w:p>"
    )

    extraction = extract("notes.docx", docx_body(body))

    assert _paragraphs(extraction) == [("paragraph", "See the results on page 7 (final)")]


def test_a_document_without_a_styles_part_is_read_as_plain_paragraphs() -> None:
    data = docx_body(_p("Suite: retrieval-v2."), without=("word/styles.xml",))

    assert _paragraphs(extract("notes.docx", data)) == [("paragraph", "Suite: retrieval-v2.")]


def test_line_breaks_and_tabs_inside_a_paragraph_are_kept() -> None:
    body = "<w:p><w:r><w:t>6</w:t><w:tab/><w:t>of 10</w:t><w:br/><w:t>passed</w:t></w:r></w:p>"

    assert _paragraphs(extract("notes.docx", docx_body(body))) == [
        ("paragraph", "6\tof 10\npassed")
    ]


@pytest.mark.parametrize(
    "members",
    [
        pytest.param(("[Content_Types].xml",), id="no content types"),
        pytest.param(("_rels/.rels",), id="no package relationships"),
    ],
)
def test_a_package_missing_the_parts_that_say_where_its_document_is_is_unreadable(
    members: tuple[str, ...],
) -> None:
    data = docx_body(_p("Hello."), without=members)

    with pytest.raises(Unreadable, match=DAMAGED_DOCX):
        extract("notes.docx", data)


def test_a_hand_built_package_with_only_a_document_part_is_unreadable_with_a_sentence() -> None:
    data = zipped({"word/document.xml": b"<w:document/>"})

    with pytest.raises(Unreadable, match=DAMAGED_DOCX):
        extract("notes.docx", data)


def test_a_document_whose_xml_does_not_parse_is_unreadable_with_a_sentence() -> None:
    data = docx_body("<w:p><w:r><w:t>unclosed")

    with pytest.raises(Unreadable, match=DAMAGED_DOCX):
        extract("notes.docx", data)


def test_the_sentence_for_a_damaged_document_says_what_it_is() -> None:
    assert DAMAGED_DOCX == "This Word document is damaged or incomplete, so it could not be read."
