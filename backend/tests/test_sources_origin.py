"""Where a source came from: what is kept of it, and how it is cleaned."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from groundscribe.accounts.errors import InvalidInput
from groundscribe.sources import naming
from groundscribe.sources.origin import Origin, clean_origin


def test_nothing_said_is_nothing_kept() -> None:
    assert clean_origin() == Origin()
    assert clean_origin(location="  ", revision="", author="\t", recorded_at="  ") == Origin()


def test_what_is_said_is_trimmed_and_has_its_control_characters_removed() -> None:
    kept = clean_origin(
        location="  docs/notes.md\x00\n ",
        revision="a1b2c3d\x07",
        author="The" + chr(0x2028) + "evaluation team",
    )

    assert kept == Origin(
        location="docs/notes.md", revision="a1b2c3d", author="Theevaluation team", recorded_at=None
    )


def test_an_origin_is_text_and_is_not_made_into_anything_else() -> None:
    kept = clean_origin(location="../../etc/passwd")

    assert kept.location == "../../etc/passwd"
    assert clean_origin(location="https://example.com/a?b=c").location == (
        "https://example.com/a?b=c"
    )


@pytest.mark.parametrize(
    ("field", "limit"),
    [("origin", 1000), ("origin_revision", 200), ("origin_author", 200)],
)
def test_each_field_has_its_own_length_and_names_itself_when_it_is_over(
    field: str, limit: int
) -> None:
    keyword = {"origin": "location", "origin_revision": "revision", "origin_author": "author"}

    assert clean_origin(**{keyword[field]: "x" * limit}) is not None
    with pytest.raises(InvalidInput) as refused:
        clean_origin(**{keyword[field]: "x" * (limit + 1)})

    assert refused.value.field == field
    assert str(refused.value) == f"The {field} can be up to {limit:,} characters long."


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("2026-03-04", datetime(2026, 3, 4, tzinfo=UTC)),
        ("2026-03-04T12:30:00", datetime(2026, 3, 4, 12, 30, tzinfo=UTC)),
        ("2026-03-04T12:30:00Z", datetime(2026, 3, 4, 12, 30, tzinfo=UTC)),
        ("2026-03-04T12:30:00+02:00", datetime(2026, 3, 4, 10, 30, tzinfo=UTC)),
        ("2026-03-04 12:30:00.250000", datetime(2026, 3, 4, 12, 30, 0, 250000, tzinfo=UTC)),
    ],
)
def test_a_time_is_read_as_iso_8601_and_kept_in_utc(given: str, expected: datetime) -> None:
    kept = clean_origin(recorded_at=given).recorded_at

    assert kept == expected
    assert kept is not None and kept.utcoffset() == timedelta(0)


def test_a_time_with_an_offset_keeps_the_instant() -> None:
    kept = clean_origin(recorded_at="2026-03-04T00:30:00-05:00").recorded_at

    assert kept == datetime(2026, 3, 4, 0, 30, tzinfo=timezone(timedelta(hours=-5)))


@pytest.mark.parametrize(
    "given", ["yesterday", "2026-13-01", "04/03/2026", "2026-03-04T25:00", "9" * 80]
)
def test_a_time_that_is_not_iso_8601_is_refused_with_the_field_and_an_example(given: str) -> None:
    with pytest.raises(InvalidInput) as refused:
        clean_origin(recorded_at=given)

    assert refused.value.field == "origin_recorded_at"
    assert "2026-03-04T12:00:00Z" in str(refused.value) or "64 characters" in str(refused.value)


def test_free_text_may_be_left_out_and_is_otherwise_bounded() -> None:
    assert naming.optional_text(None, limit=5, field="x") is None
    assert naming.optional_text(" \n ", limit=5, field="x") is None
    assert naming.optional_text(" abc ", limit=5, field="x") == "abc"
    with pytest.raises(InvalidInput, match=r"The x can be up to 5 characters long\."):
        naming.optional_text("abcdef", limit=5, field="x")
