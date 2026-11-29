"""Where each comment's text is, and which comments are answered together."""

from __future__ import annotations

from typing import Any

import pytest

from document_helpers import comment, doc, paragraph, text
from groundscribe.editing.scopes import Plan, Scope, intersects, locate, union
from groundscribe.editing.snapshot import CommentView


def _views(*ids: str) -> list[CommentView]:
    return [CommentView(comment_id, f"Instruction {comment_id}") for comment_id in ids]


def _shape(plan: Plan) -> list[tuple[Scope, list[str]]]:
    return [(group.scope, [member.id for member in group.comments]) for group in plan.groups]


def _marked(content: str, *ids: str) -> dict[str, Any]:
    return text(content, *(comment(comment_id) for comment_id in ids))


def test_a_mark_inside_one_block_is_the_range_from_its_first_to_its_last_marked_character() -> None:
    document = doc(paragraph(1, "Lead ", _marked("the marked words", "a"), " tail"))

    plan = locate(document, _views("a"))

    assert _shape(plan) == [(Scope(0, 0, (5, 21)), ["a"])]
    assert plan.missing == ()


def test_formatting_that_splits_a_mark_leaves_it_one_range() -> None:
    document = doc(
        paragraph(
            1,
            "Lead ",
            _marked("the ", "a"),
            text("marked", {"type": "bold"}, comment("a")),
            _marked(" words", "a"),
            " tail",
        )
    )

    assert _shape(locate(document, _views("a"))) == [(Scope(0, 0, (5, 21)), ["a"])]


def test_a_gap_inside_one_block_is_part_of_the_range() -> None:
    document = doc(paragraph(1, _marked("one", "a"), " and ", _marked("two", "a"), " tail"))

    assert _shape(locate(document, _views("a"))) == [(Scope(0, 0, (0, 11)), ["a"])]


def test_a_mark_that_touches_several_blocks_is_those_blocks_whole_and_the_ones_between() -> None:
    document = doc(
        paragraph(1, "First."),
        paragraph(2, "Second ", _marked("starts", "a")),
        paragraph(3, "Third."),
        paragraph(4, _marked("ends", "a"), " here"),
        paragraph(5, "Last."),
    )

    assert _shape(locate(document, _views("a"))) == [(Scope(1, 3), ["a"])]


def test_offsets_count_utf16_units() -> None:
    document = doc(paragraph(1, "😀 ", _marked("𐍈𐍈", "a"), " 😀"))

    assert _shape(locate(document, _views("a"))) == [(Scope(0, 0, (3, 7)), ["a"])]


def test_a_comment_whose_mark_is_not_in_the_document_is_missing() -> None:
    document = doc(paragraph(1, "Lead ", _marked("words", "a")))

    plan = locate(document, _views("a", "gone"))

    assert [view.id for view in plan.missing] == ["gone"]
    assert _shape(plan) == [(Scope(0, 0, (5, 10)), ["a"])]


def test_ranges_that_overlap_in_one_block_are_one_group_with_the_union_as_scope() -> None:
    document = doc(
        paragraph(
            1,
            "x",
            _marked("ab", "a"),
            text("cd", comment("a"), comment("b")),
            _marked("ef", "b"),
            "y",
        )
    )

    assert _shape(locate(document, _views("a", "b"))) == [(Scope(0, 0, (1, 7)), ["a", "b"])]


def test_ranges_that_only_touch_in_one_block_are_independent() -> None:
    document = doc(paragraph(1, _marked("first", "a"), _marked("second", "b"), " tail"))

    assert _shape(locate(document, _views("a", "b"))) == [
        (Scope(0, 0, (0, 5)), ["a"]),
        (Scope(0, 0, (5, 11)), ["b"]),
    ]


def test_ranges_apart_in_one_block_are_independent() -> None:
    document = doc(paragraph(1, _marked("one", "a"), " middle ", _marked("two", "b")))

    assert [comments for _, comments in _shape(locate(document, _views("a", "b")))] == [
        ["a"],
        ["b"],
    ]


def test_ranges_in_different_blocks_are_independent() -> None:
    document = doc(paragraph(1, _marked("one", "a")), paragraph(2, _marked("two", "b")))

    assert _shape(locate(document, _views("a", "b"))) == [
        (Scope(0, 0, (0, 3)), ["a"]),
        (Scope(1, 1, (0, 3)), ["b"]),
    ]


def test_a_blocks_scope_and_a_range_that_share_a_block_are_one_group_of_whole_blocks() -> None:
    document = doc(
        paragraph(1, "Plain."),
        paragraph(2, "Lead ", _marked("start", "a")),
        paragraph(3, _marked("end", "a"), " and ", _marked("other", "b"), " tail"),
        paragraph(4, "Plain."),
    )

    assert _shape(locate(document, _views("a", "b"))) == [(Scope(1, 2), ["a", "b"])]


def test_a_range_in_a_block_the_blocks_scope_covers_between_its_ends_joins_it() -> None:
    document = doc(
        paragraph(1, _marked("start", "a")),
        paragraph(2, "Middle ", _marked("words", "b"), " here"),
        paragraph(3, _marked("end", "a")),
    )

    assert _shape(locate(document, _views("a", "b"))) == [(Scope(0, 2), ["a", "b"])]


def test_two_blocks_scopes_that_share_a_block_are_one_group() -> None:
    document = doc(
        paragraph(1, _marked("one", "a")),
        paragraph(2, text("two", comment("a"), comment("b"))),
        paragraph(3, _marked("three", "b")),
        paragraph(4, "Plain."),
    )

    assert _shape(locate(document, _views("a", "b"))) == [(Scope(0, 2), ["a", "b"])]


def test_blocks_scopes_that_do_not_share_a_block_are_independent() -> None:
    document = doc(
        paragraph(1, _marked("one", "a")),
        paragraph(2, _marked("two", "a")),
        paragraph(3, _marked("three", "b")),
        paragraph(4, _marked("four", "b")),
    )

    assert _shape(locate(document, _views("a", "b"))) == [
        (Scope(0, 1), ["a"]),
        (Scope(2, 3), ["b"]),
    ]


def test_a_comment_that_bridges_two_groups_joins_them() -> None:
    document = doc(
        paragraph(
            1,
            _marked("aaaa", "a"),
            text("bb", comment("a"), comment("c")),
            _marked("cccc", "c"),
            text("dd", comment("c"), comment("b")),
            _marked("bbbb", "b"),
        )
    )

    assert _shape(locate(document, _views("a", "b", "c"))) == [
        (Scope(0, 0, (0, 16)), ["a", "c", "b"])
    ]


def test_groups_and_the_comments_in_them_are_in_document_order_whatever_order_they_come_in() -> (
    None
):
    document = doc(
        paragraph(1, "x", _marked("late", "z")),
        paragraph(2, "y ", _marked("early", "b"), text(" mid", comment("b"), comment("a"))),
    )

    assert _shape(locate(document, _views("z", "a", "b"))) == [
        (Scope(0, 0, (1, 5)), ["z"]),
        (Scope(1, 1, (2, 11)), ["b", "a"]),
    ]


def test_a_document_with_no_comments_has_no_groups() -> None:
    plan = locate(doc(paragraph(1, "Plain.")), [])

    assert plan == Plan((), ())


@pytest.mark.parametrize(
    ("left", "right", "shared"),
    [
        (Scope(0, 0, (0, 5)), Scope(0, 0, (4, 9)), True),
        (Scope(0, 0, (0, 5)), Scope(0, 0, (5, 9)), False),
        (Scope(0, 0, (2, 3)), Scope(0, 0, (0, 9)), True),
        (Scope(0, 0, (0, 5)), Scope(1, 1, (0, 5)), False),
        (Scope(0, 0, (0, 5)), Scope(0, 1), True),
        (Scope(2, 2, (0, 5)), Scope(0, 1), False),
        (Scope(0, 2), Scope(2, 4), True),
        (Scope(0, 1), Scope(2, 4), False),
    ],
)
def test_scopes_intersect_when_they_share_text(left: Scope, right: Scope, shared: bool) -> None:
    assert intersects(left, right) is shared
    assert intersects(right, left) is shared


def test_the_union_of_two_ranges_in_one_block_is_a_range_and_otherwise_whole_blocks() -> None:
    assert union(Scope(1, 1, (4, 9)), Scope(1, 1, (0, 6))) == Scope(1, 1, (0, 9))
    assert union(Scope(1, 1, (4, 9)), Scope(2, 3)) == Scope(1, 3)
    assert union(Scope(0, 1), Scope(1, 1, (4, 9))) == Scope(0, 1)
