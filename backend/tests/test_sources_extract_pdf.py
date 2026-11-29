"""Reading PDFs: pages, the paragraphs on them, and the files that cannot be read."""

from __future__ import annotations

import itertools

import pytest

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import TOO_SLOW, Deadline
from groundscribe.sources.extract.pdf import (
    NO_TEXT,
    NOT_A_PDF,
    PASSWORD_PROTECTED,
    extract_pdf,
)
from groundscribe.sources.formats import extract
from groundscribe.sources.limits import MAX_PDF_PAGES
from source_helpers import assert_located, encrypted, pdf

DESIGN_DOC = pdf(
    "Retrieval design\n\nSuite: retrieval-v2. 6 of 10 tests passed.",
    "Failed: Q3, Q5, Q8, Q9.",
    "Reranker was on.\n\nOld index: 7 of 10.\n\nTODO: rerun.",
)


def test_each_paragraph_is_addressed_by_its_page_and_its_place_on_it() -> None:
    extraction = extract_pdf(DESIGN_DOC)

    assert extraction.locator_kind is LocatorKind.PAGE
    assert [(s.kind, s.text, s.locator) for s in extraction.segments] == [
        (SegmentKind.PARAGRAPH, "Retrieval design", {"page": 1, "paragraph": 1}),
        (
            SegmentKind.PARAGRAPH,
            "Suite: retrieval-v2. 6 of 10 tests passed.",
            {"page": 1, "paragraph": 2},
        ),
        (SegmentKind.PARAGRAPH, "Failed: Q3, Q5, Q8, Q9.", {"page": 2, "paragraph": 1}),
        (SegmentKind.PARAGRAPH, "Reranker was on.", {"page": 3, "paragraph": 1}),
        (SegmentKind.PARAGRAPH, "Old index: 7 of 10.", {"page": 3, "paragraph": 2}),
        (SegmentKind.PARAGRAPH, "TODO: rerun.", {"page": 3, "paragraph": 3}),
    ]
    assert_located(extraction)


def test_the_text_is_the_pages_joined_by_a_blank_line() -> None:
    extraction = extract_pdf(pdf("First page.", "Second page."))

    assert extraction.text == "First page.\n\nSecond page."
    assert extraction.note is None


def test_a_page_with_no_text_is_skipped_but_the_pages_after_it_keep_their_numbers() -> None:
    extraction = extract_pdf(pdf("First page.", "", "Third page."))

    assert [s.locator["page"] for s in extraction.segments] == [1, 3]
    assert extraction.text == "First page.\n\nThird page."
    assert_located(extraction)


def test_a_page_without_blank_lines_is_one_segment() -> None:
    (segment,) = extract_pdf(pdf("one line\nand another")).segments

    assert segment.text == "one line\nand another"


def test_pages_beyond_the_cap_are_not_read_and_the_note_says_so() -> None:
    extraction = extract_pdf(pdf("One.", "Two.", "Three."), max_pages=2)

    assert [s.text for s in extraction.segments] == ["One.", "Two."]
    assert extraction.note == "Only the first 2 pages were read."
    assert_located(extraction)


def test_the_cap_is_two_thousand_pages() -> None:
    assert MAX_PDF_PAGES == 2_000


def test_a_pdf_that_needs_a_password_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=PASSWORD_PROTECTED):
        extract_pdf(encrypted(DESIGN_DOC, "secret"))


def test_a_pdf_that_opens_with_an_empty_password_is_read() -> None:
    extraction = extract_pdf(encrypted(pdf("Readable."), ""))

    assert [s.text for s in extraction.segments] == ["Readable."]


def test_a_pdf_with_no_text_on_any_page_is_taken_for_a_scan() -> None:
    with pytest.raises(Unreadable, match=NO_TEXT):
        extract_pdf(pdf("", ""))


def test_a_file_named_pdf_that_is_not_one_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_A_PDF):
        extract("design-doc.pdf", b"Suite: retrieval-v2.")


def test_a_nul_in_a_pages_text_is_dropped() -> None:
    extraction = extract_pdf(pdf("six\x00of ten"))

    assert extraction.text == "sixof ten"


def test_reading_stops_between_pages_when_the_time_is_up() -> None:
    seconds = itertools.count()
    deadline = Deadline(1, clock=lambda: float(next(seconds)))

    with pytest.raises(Unreadable, match=TOO_SLOW):
        extract_pdf(
            pdf(*[f"Page {number} of the report." for number in range(10)]), deadline=deadline
        )
