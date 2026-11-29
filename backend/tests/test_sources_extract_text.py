"""Reading text and Markdown: blocks, kinds and line numbers, and what counts as text."""

from __future__ import annotations

import itertools
import random
import re

import pytest

from groundscribe.sources import formats
from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.deadline import TOO_SLOW, Deadline
from groundscribe.sources.extract.result import Extraction, within
from groundscribe.sources.extract.text import NOT_TEXT, extract_text, read_text
from groundscribe.sources.formats import (
    EMPTY,
    TOO_MANY_SEGMENTS,
    UNSUPPORTED,
    Format,
    extract,
    kind_of,
)
from groundscribe.sources.segmenting import _fence_ends, _Line
from source_helpers import assert_located

NOTES = (
    "# Run on the new index\n"
    "\n"
    "Suite: retrieval-v2. 6 of 10 tests passed.\n"
    "Failed: Q3, Q5, Q8, Q9.\n"
    "\n"
    "Reranker was on for this run.\n"
    "\n"
    "- Old index, same suite: 7 of 10.\n"
    "- TODO: rerun with chunk overlap.\n"
    "\n"
    "```python\n"
    "def rerun():\n"
    "\n"
    "    return None\n"
    "```\n"
    "\n"
    "> Seen on the dashboard.\n"
)


def _outline(extraction: Extraction) -> list[tuple[SegmentKind, int, int]]:
    return [(s.kind, s.locator["line_start"], s.locator["line_end"]) for s in extraction.segments]


def test_markdown_is_cut_into_blocks_addressed_by_their_first_and_last_line() -> None:
    extraction = extract_text(NOTES.encode(), markdown=True)

    assert extraction.locator_kind is LocatorKind.LINE
    assert _outline(extraction) == [
        (SegmentKind.HEADING, 1, 1),
        (SegmentKind.PARAGRAPH, 3, 4),
        (SegmentKind.PARAGRAPH, 6, 6),
        (SegmentKind.LIST, 8, 9),
        (SegmentKind.CODE, 11, 15),
        (SegmentKind.QUOTE, 17, 17),
    ]
    assert extraction.segments[1].text == (
        "Suite: retrieval-v2. 6 of 10 tests passed.\nFailed: Q3, Q5, Q8, Q9."
    )
    assert_located(extraction)


def test_a_fenced_block_is_one_segment_even_when_it_holds_a_blank_line() -> None:
    extraction = extract_text(NOTES.encode(), markdown=True)

    code = extraction.segments[4]
    assert code.text == "```python\ndef rerun():\n\n    return None\n```"


def test_a_tilde_fence_needs_a_tilde_fence_to_close_it() -> None:
    text = "~~~\nfirst\n```\n\nstill code\n~~~\n\nafter\n"

    extraction = extract_text(text.encode(), markdown=True)

    assert _outline(extraction) == [(SegmentKind.CODE, 1, 6), (SegmentKind.PARAGRAPH, 8, 8)]


def test_a_fence_that_is_never_closed_is_ordinary_text() -> None:
    extraction = extract_text(b"```\nno end\n\nnext\n", markdown=True)

    assert _outline(extraction) == [(SegmentKind.PARAGRAPH, 1, 2), (SegmentKind.PARAGRAPH, 4, 4)]


def test_a_fence_ends_the_paragraph_above_it() -> None:
    extraction = extract_text(b"Run it:\n```\nmake\n```\nDone.\n", markdown=True)

    assert _outline(extraction) == [
        (SegmentKind.PARAGRAPH, 1, 1),
        (SegmentKind.CODE, 2, 4),
        (SegmentKind.PARAGRAPH, 5, 5),
    ]


def test_a_heading_is_a_block_of_its_own_even_without_blank_lines_around_it() -> None:
    extraction = extract_text(b"Before.\n## Section\nAfter.\n", markdown=True)

    assert [(s.kind, s.text) for s in extraction.segments] == [
        (SegmentKind.PARAGRAPH, "Before."),
        (SegmentKind.HEADING, "## Section"),
        (SegmentKind.PARAGRAPH, "After."),
    ]


@pytest.mark.parametrize("line", ["#hashtag", "####### seven", "text # not at the start"])
def test_only_a_hash_run_of_one_to_six_followed_by_a_space_is_a_heading(line: str) -> None:
    (segment,) = extract_text(line.encode(), markdown=True).segments

    assert segment.kind is SegmentKind.PARAGRAPH


def test_lists_are_bullets_or_numbers_and_every_line_must_be_an_item() -> None:
    extraction = extract_text(
        b"* one\n+ two\n  - nested\n\n1. first\n2. second\n\n- item\ncontinued\n\n**bold** line\n",
        markdown=True,
    )

    assert [s.kind for s in extraction.segments] == [
        SegmentKind.LIST,
        SegmentKind.LIST,
        SegmentKind.PARAGRAPH,
        SegmentKind.PARAGRAPH,
    ]


def test_a_quote_is_every_line_beginning_with_an_angle_bracket() -> None:
    extraction = extract_text(b"> one\n> two\n\n> one\nplain\n", markdown=True)

    assert [s.kind for s in extraction.segments] == [SegmentKind.QUOTE, SegmentKind.PARAGRAPH]


def test_plain_text_has_paragraphs_and_code_and_nothing_else() -> None:
    extraction = extract_text(
        b"# not a heading\n\n- not a list\n\n```\ncode\n\nmore\n```\n", markdown=False
    )

    assert [s.kind for s in extraction.segments] == [
        SegmentKind.PARAGRAPH,
        SegmentKind.PARAGRAPH,
        SegmentKind.CODE,
    ]
    assert_located(extraction)


def test_blank_lines_made_of_spaces_still_separate_blocks_and_leading_blanks_are_skipped() -> None:
    extraction = extract_text(b"\n\n  \nfirst\n \t \nsecond\n\n\n", markdown=False)

    assert [(s.text, s.locator) for s in extraction.segments] == [
        ("first", {"line_start": 4, "line_end": 4}),
        ("second", {"line_start": 6, "line_end": 6}),
    ]


def test_every_kind_of_line_ending_becomes_a_newline_and_offsets_follow_the_new_text() -> None:
    extraction = extract_text(b"one\r\ntwo\r\n\r\nthree\rfour", markdown=False)

    assert extraction.text == "one\ntwo\n\nthree\nfour"
    assert [(s.text, s.locator["line_start"]) for s in extraction.segments] == [
        ("one\ntwo", 1),
        ("three\nfour", 4),
    ]
    assert_located(extraction)


def test_a_utf8_byte_order_mark_is_not_part_of_the_text() -> None:
    assert read_text(b"\xef\xbb\xbfSuite: retrieval-v2.") == "Suite: retrieval-v2."


@pytest.mark.parametrize("encoding", ["utf-16-le", "utf-16-be"])
def test_utf16_is_read_when_a_byte_order_mark_says_so(encoding: str) -> None:
    mark = b"\xff\xfe" if encoding.endswith("le") else b"\xfe\xff"
    data = mark + "Résultats: 6 of 10.".encode(encoding)

    assert read_text(data) == "Résultats: 6 of 10."


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b"\x89PNG\r\n\x1a\n\xff\xfe\x00\x01", id="binary"),
        pytest.param(b"\xff\xfe\x00", id="utf16 cut in the middle of a character"),
        pytest.param("text".encode("utf-16-le"), id="utf16 with no mark"),
        pytest.param(b"text\x00more", id="a NUL"),
    ],
)
def test_bytes_that_are_not_text_are_unreadable(data: bytes) -> None:
    with pytest.raises(Unreadable, match=NOT_TEXT):
        read_text(data)


# ---------------------------------------------------------------- through formats


def test_a_file_named_txt_that_is_not_text_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_TEXT):
        extract("results.txt", bytes(range(128, 256)))


@pytest.mark.parametrize("data", [b"", b" \n\t\r\n "])
def test_an_empty_file_and_one_of_only_whitespace_are_empty(data: bytes) -> None:
    with pytest.raises(Unreadable, match=EMPTY):
        extract("eval-run-notes.md", data)


def test_a_kind_of_file_that_is_not_read_says_it_is_kept_and_can_be_cited_by_hand() -> None:
    with pytest.raises(Unreadable, match=UNSUPPORTED):
        extract("whiteboard-photo.png", b"\x89PNG\r\n")
    assert UNSUPPORTED == (
        "This kind of file cannot be read as text. The original is kept and can be cited by hand."
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("eval-run-notes.md", Format.MARKDOWN),
        ("Notes.MARKDOWN", Format.MARKDOWN),
        ("results.log", Format.PLAIN),
        ("config.yaml", Format.PLAIN),
        ("query.sql", Format.PLAIN),
        ("retrieval-results.csv", Format.CSV),
        ("retrieval-results.tsv", Format.TSV),
        ("design-doc.pdf", Format.PDF),
        ("old-draft.docx", Format.DOCX),
        ("old-draft.doc", Format.OTHER),
        ("photo.png", Format.OTHER),
        ("README", Format.OTHER),
    ],
)
def test_the_extension_decides_how_a_file_is_read(name: str, expected: Format) -> None:
    assert kind_of(name).format is expected


def test_a_text_is_cut_after_the_last_segment_that_fits_and_says_so() -> None:
    extraction = extract_text(b"aaaa\n\nbbbb\n\ncccc\n", markdown=False)

    cut = within(extraction, 11)

    assert cut.text == "aaaa\n\nbbbb"
    assert [s.text for s in cut.segments] == ["aaaa", "bbbb"]
    assert cut.note == "The rest of the text was not read because it is too long."
    assert_located(cut)
    assert within(extraction, len(extraction.text)) is extraction


def test_a_text_whose_first_segment_is_over_the_limit_is_unreadable() -> None:
    with pytest.raises(Unreadable, match="too long"):
        within(extract_text(b"a very long first paragraph", markdown=False), 5)


def test_the_limit_on_extracted_text_applies_to_every_format(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("groundscribe.sources.formats.MAX_EXTRACTED_CHARS", 12)

    extraction = extract("notes.txt", b"first\n\nsecond\n\nthird\n")

    assert [s.text for s in extraction.segments] == ["first"]
    assert extraction.note is not None


# ---------------------------------------------------------------- reading time and size


def _fence_end_by_scanning(lines: list[str], index: int) -> int | None:
    """What the fence opened by line ``index`` ends at, found the slow way, line by line."""
    opening = re.match(r"^ {0,3}(`{3,}|~{3,})", lines[index])
    if opening is None:
        return None
    marker = opening.group(1)
    closing = re.compile(rf" {{0,3}}{re.escape(marker[0])}{{{len(marker)},}}\s*")
    return next(
        (later for later in range(index + 1, len(lines)) if closing.fullmatch(lines[later])), None
    )


def test_every_fence_is_paired_with_the_line_that_closes_it_as_a_line_by_line_scan_would() -> None:
    pieces = ["```", "````", "~~~", "~~~~", "```a", "   ```", "    ```", "text", "", "``` ", "``"]
    rng = random.Random(7)
    for _ in range(300):
        lines = [rng.choice(pieces) for _ in range(rng.randint(1, 14))]
        found = _fence_ends([_Line(0, line) for line in lines])

        assert found == {
            index: end
            for index in range(len(lines))
            if (end := _fence_end_by_scanning(lines, index)) is not None
        }, lines


def test_many_lines_that_open_a_fence_nothing_closes_are_read_in_linear_time() -> None:
    lines = 50_000
    deadline = Deadline(20)

    extraction = extract_text(b"```a\n" * lines, markdown=True, deadline=deadline)

    # Quadratic reading took minutes; linear reading takes a fraction of a second.
    deadline.check()
    assert len(extraction.segments) == 1
    assert extraction.segments[0].locator == {"line_start": 1, "line_end": lines}


def test_many_openers_waiting_on_longer_markers_are_settled_once_each() -> None:
    lines = 50_000
    text = "````a\n```\n" * lines + "````\n"
    deadline = Deadline(20)

    extraction = extract_text(text.encode(), markdown=True, deadline=deadline)

    deadline.check()
    assert [s.kind for s in extraction.segments] == [SegmentKind.CODE]


def test_reading_stops_between_blocks_when_the_time_is_up() -> None:
    seconds = itertools.count()
    deadline = Deadline(5, clock=lambda: float(next(seconds)))

    with pytest.raises(Unreadable, match=TOO_SLOW):
        extract_text(b"block\n\n" * 20, markdown=False, deadline=deadline)


def test_a_file_that_runs_out_of_time_is_unreadable_not_failed() -> None:
    with pytest.raises(Unreadable, match=TOO_SLOW):
        extract("notes.md", b"one\n\ntwo\n", deadline=Deadline(-1))


def test_a_file_with_more_passages_than_the_limit_is_unreadable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(formats, "MAX_SEGMENTS", 3)

    assert len(extract("notes.md", b"a\n\nb\n\nc\n").segments) == 3
    with pytest.raises(Unreadable, match=r"too many rows or paragraphs"):
        extract("notes.md", b"a\n\nb\n\nc\n\nd\n")


def test_the_sentence_for_too_many_passages_names_the_limit() -> None:
    assert TOO_MANY_SEGMENTS == (
        "The file has too many rows or paragraphs to be used as a source (more than 50,000)."
    )
