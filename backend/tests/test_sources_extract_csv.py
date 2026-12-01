"""Reading tables: the header is row 0, each data row is the lines it came from."""

from __future__ import annotations

import itertools

import pytest

from groundscribe.sources.enums import LocatorKind, SegmentKind
from groundscribe.sources.errors import Unreadable
from groundscribe.sources.extract.csv import NOT_VALID_CSV, extract_csv, table_rows
from groundscribe.sources.extract.deadline import TOO_SLOW, Deadline
from groundscribe.sources.extract.text import NOT_TEXT
from groundscribe.sources.formats import EMPTY, extract
from groundscribe.sources.limits import MAX_CSV_ROWS
from source_helpers import assert_located

RESULTS = "test,suite,passed\nQ1,retrieval-v2,yes\nQ2,retrieval-v2,no\nQ3,retrieval-v2,no\n"


def test_each_row_is_a_segment_addressed_by_its_number_and_the_header_names() -> None:
    extraction = extract_csv(RESULTS.encode(), default_delimiter=",")

    assert extraction.locator_kind is LocatorKind.ROW
    assert extraction.text == RESULTS
    assert [(s.kind, s.text, s.locator["row"]) for s in extraction.segments] == [
        (SegmentKind.ROW, "test,suite,passed", 0),
        (SegmentKind.ROW, "Q1,retrieval-v2,yes", 1),
        (SegmentKind.ROW, "Q2,retrieval-v2,no", 2),
        (SegmentKind.ROW, "Q3,retrieval-v2,no", 3),
    ]
    assert all(s.locator["columns"] == ["test", "suite", "passed"] for s in extraction.segments)
    assert_located(extraction)


def test_a_quoted_field_with_a_comma_and_a_line_break_stays_in_its_row() -> None:
    data = 'name,note\n"Q1, first","line one\nline two"\nQ2,plain\n'

    extraction = extract_csv(data.encode(), default_delimiter=",")

    assert [s.text for s in extraction.segments] == [
        "name,note",
        '"Q1, first","line one\nline two"',
        "Q2,plain",
    ]
    assert [s.locator["row"] for s in extraction.segments] == [0, 1, 2]
    assert_located(extraction)


def test_line_endings_are_newlines_and_blank_lines_are_not_rows() -> None:
    extraction = extract_csv(b"a,b\r\n\r\n1,2\r\n\r\n3,4", default_delimiter=",")

    assert extraction.text == "a,b\n\n1,2\n\n3,4"
    assert [(s.text, s.locator["row"]) for s in extraction.segments] == [
        ("a,b", 0),
        ("1,2", 1),
        ("3,4", 2),
    ]
    assert_located(extraction)


@pytest.mark.parametrize(
    ("name", "text", "columns"),
    [
        ("export.csv", "a;b;c\n1;2;3\n", ["a", "b", "c"]),
        ("export.csv", "a\tb\tc\n1\t2\t3\n", ["a", "b", "c"]),
        ("export.tsv", "a,b,c\n1,2,3\n", ["a", "b", "c"]),
        ("export.tsv", "a\tb\tc\n1\t2\t3\n", ["a", "b", "c"]),
        ("export.csv", "a,b;c\n1,2;3\n", ["a", "b;c"]),
        ("export.csv", "only\nvalue\n", ["only"]),
    ],
)
def test_the_delimiter_is_the_one_that_splits_the_header_into_most_columns(
    name: str, text: str, columns: list[str]
) -> None:
    extraction = extract(name, text.encode())

    assert extraction.segments[1].locator["columns"] == columns


def test_a_header_with_nothing_after_it_is_a_table_of_one_row() -> None:
    extraction = extract_csv(b"test,suite,passed\n", default_delimiter=",")

    assert [s.locator["row"] for s in extraction.segments] == [0]
    assert extraction.note is None


def test_rows_beyond_the_cap_are_not_read_and_the_note_says_so() -> None:
    data = "n\n" + "".join(f"{n}\n" for n in range(1, 6))

    extraction = extract_csv(data.encode(), default_delimiter=",", max_rows=3)

    assert [s.text for s in extraction.segments] == ["n", "1", "2", "3"]
    assert extraction.text == "n\n1\n2\n3"
    assert extraction.note == "Only the first 3 rows were read."
    assert_located(extraction)


def test_a_table_of_exactly_the_cap_is_read_whole() -> None:
    data = "n\n" + "".join(f"{n}\n" for n in range(1, 4))

    extraction = extract_csv(data.encode(), default_delimiter=",", max_rows=3)

    assert len(extraction.segments) == 4
    assert extraction.note is None


def test_the_cap_is_twenty_thousand_rows() -> None:
    assert MAX_CSV_ROWS == 20_000


def test_a_table_that_is_not_text_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_TEXT):
        extract("results.csv", b"\xff\xfe\x00\x01\x02")


def test_a_table_of_blank_lines_is_empty() -> None:
    with pytest.raises(Unreadable, match=EMPTY):
        extract("results.csv", b"\n\n \n")


def test_a_quote_that_is_never_closed_makes_the_file_unreadable_not_failed() -> None:
    # The unclosed quote swallows everything after it into one field, which is
    # more than the csv module accepts in a field.
    data = 'name,note\nQ1,"a stray quote\n' + "more text\n" * 20_000

    with pytest.raises(Unreadable, match=NOT_VALID_CSV):
        extract("results.csv", data.encode())
    assert NOT_VALID_CSV == (
        "The file is not valid CSV: a quoted field is never closed or is too long."
    )


def test_a_header_line_longer_than_a_field_may_be_is_unreadable() -> None:
    with pytest.raises(Unreadable, match=NOT_VALID_CSV):
        extract("results.csv", b'"' + b"x" * 200_000 + b"\n1\n")


def test_reading_stops_between_rows_when_the_time_is_up() -> None:
    seconds = itertools.count()
    deadline = Deadline(5, clock=lambda: float(next(seconds)))
    data = "n\n" + "1\n" * 50

    with pytest.raises(Unreadable, match=TOO_SLOW):
        extract_csv(data.encode(), default_delimiter=",", deadline=deadline)


def test_the_rows_of_a_table_are_numbered_as_the_segments_are() -> None:
    data = 'name,note\n\n"Q1, first","line one\nline two"\n  \n,\nQ2,plain\n'

    extraction = extract_csv(data.encode(), default_delimiter=",")
    rows = table_rows(extraction.text, ",")

    assert rows == [
        ["name", "note"],
        ["Q1, first", "line one\nline two"],
        ["  "],
        ["", ""],
        ["Q2", "plain"],
    ]
    assert [segment.locator["row"] for segment in extraction.segments] == list(range(len(rows)))


def test_the_delimiter_of_a_table_is_the_one_that_splits_its_header_the_most() -> None:
    assert table_rows("a;b;c\n1;2;3\n", ",") == [["a", "b", "c"], ["1", "2", "3"]]
    assert table_rows("a,b\tc\n1,2\t3\n", "\t") == [["a,b", "c"], ["1,2", "3"]]
