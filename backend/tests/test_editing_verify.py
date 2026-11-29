"""What of the model's answer is kept: the replacement, the figures to look at, the suggestions."""

from __future__ import annotations

from document_helpers import doc, heading, paragraph, text
from groundscribe.checking.snapshot import Segment
from groundscribe.document import Document
from groundscribe.editing.material import Article, Material, prepare
from groundscribe.editing.proposer import BlocksEdit, Elsewhere
from groundscribe.editing.scopes import Group, Scope
from groundscribe.editing.snapshot import CommentView
from groundscribe.editing.verify import Suggestion, Verified, target_of, verify

BOLD = {"type": "bold"}

ARTICLE = doc(
    heading(1, "Results"),
    paragraph(2, "We ran the suite and ", text("6 of 10 tests passed", BOLD), " on Monday."),
    paragraph(3, "The reranker was off for this run. Latency stayed low."),
    paragraph(4, "Summary: 6 of 10 tests passed, as noted above."),
)
SOURCE = Segment(
    "s1",
    "Notes",
    1,
    0,
    "Suite: retrieval-v2. 6 of 10 tests passed in 14 s.",
    {"line_start": 1, "line_end": 1},
)
FIGURE_SCOPE = Scope(1, 1, (21, 41))


def _prepared(
    scope: Scope, instruction: str = "Shorten it.", document: Document = ARTICLE
) -> tuple[Article, Material]:
    article = Article.read(document, (), (SOURCE,))
    group = Group(scope, (CommentView("c1", instruction),))
    return article, prepare(article, group)


def _answer(replacement: str, note: str | None = None, *elsewhere: Elsewhere) -> BlocksEdit:
    return BlocksEdit(replacement=replacement, note=note, elsewhere=list(elsewhere))


def _at(quote: str, replacement: str, reason: str = "It repeats the figure.") -> Elsewhere:
    return Elsewhere(quote=quote, replacement=replacement, reason=reason)


def _verified(
    answer: BlocksEdit,
    scope: Scope = FIGURE_SCOPE,
    *others: Scope,
    instruction: str = "Shorten it.",
) -> Verified:
    article, prepared = _prepared(scope, instruction)
    return verify(answer, prepared, article, [scope, *others])


# ---------------------------------------------------------------- the replacement


def test_a_changed_replacement_is_kept_with_its_note() -> None:
    result = _verified(_answer("**6 of 10 passed**", "Cut the noun."))

    assert (result.replacement, result.note) == ("**6 of 10 passed**", "Cut the noun.")


def test_a_replacement_that_is_the_passage_changes_nothing() -> None:
    assert _verified(_answer("**6 of 10 tests passed**")).replacement is None


def test_a_replacement_that_differs_only_in_spacing_changes_nothing() -> None:
    assert _verified(_answer("  **6  of 10 tests\npassed**\n")).replacement is None


def test_an_empty_replacement_deletes_the_passage() -> None:
    assert _verified(_answer("")).replacement == ""


def test_blank_lines_around_the_replacement_and_windows_line_ends_are_removed() -> None:
    assert _verified(_answer("\n\nFewer words.\r\nStill one.\n")).replacement == (
        "Fewer words.\nStill one."
    )


def test_an_empty_note_is_no_note() -> None:
    assert _verified(_answer("Fewer.", "")).note is None


# ---------------------------------------------------------------- figures


def test_a_figure_that_the_passage_the_instruction_or_a_source_states_is_not_unverified() -> None:
    result = _verified(
        _answer("6 of 10 passed in 14 s, on all 3 machines, and 0.5 s faster."),
        instruction="Say it takes 3 machines and 0.5 s less.",
    )

    assert result.unverified_figures == ()


def test_a_figure_nothing_supplied_states_is_listed_once_as_written() -> None:
    result = _verified(_answer("9 of 10 passed in 2,500 ms, so 9 of 10 again."))

    assert result.unverified_figures == ("9", "2,500")


def test_figures_are_compared_as_numbers() -> None:
    assert _verified(_answer("6.0 of 10.0 passed in 14.0 s")).unverified_figures == ()


def test_the_digits_of_a_link_address_are_not_figures() -> None:
    result = _verified(_answer("[the run](https://example.org/runs/4711?v=2) passed 6 of 10."))

    assert result.unverified_figures == ()


def test_the_article_around_the_passage_does_not_supply_figures() -> None:
    # "Monday" has no figure; the summary block states 6 of 10, the passage 6 and 10.
    assert _verified(_answer("It was 4 tests")).unverified_figures == ("4",)


# ---------------------------------------------------------------- suggestions


def _only(result: Verified) -> Suggestion:
    (suggestion,) = result.suggestions
    return suggestion


def test_a_quote_found_once_outside_the_passage_becomes_a_suggestion_with_its_place() -> None:
    result = _verified(
        _answer(
            "6 of 10 passed", None, _at("Summary: 6 of 10 tests passed", "Summary: 6 of 10 passed")
        )
    )

    suggestion = _only(result)
    assert suggestion.target == {
        "kind": "range",
        "block_id": "b000000004",
        "start": 0,
        "end": 29,
        "quote": "Summary: 6 of 10 tests passed",
    }
    assert (suggestion.original, suggestion.replacement) == (
        "Summary: 6 of 10 tests passed",
        "Summary: 6 of 10 passed",
    )
    assert (suggestion.reason, suggestion.unverified_figures, result.dropped) == (
        "It repeats the figure.",
        (),
        0,
    )


def test_a_suggestion_names_its_own_unverified_figures() -> None:
    result = _verified(_answer("Fewer.", None, _at("as noted above", "as noted on page 7")))

    assert _only(result).unverified_figures == ("7",)


def test_a_suggestions_original_keeps_the_formatting_of_the_text() -> None:
    document = doc(
        paragraph(1, "Passage here."),
        paragraph(2, "See ", text("the bold bit", BOLD), " too."),
    )
    article, prepared = _prepared(Scope(0, 0, (0, 7)), document=document)

    result = verify(
        _answer("Part.", None, _at("the bold bit", "the new bit")),
        prepared,
        article,
        [Scope(0, 0, (0, 7))],
    )

    assert _only(result).original == "**the bold bit**"


def test_a_quote_found_twice_outside_the_passage_is_dropped() -> None:
    result = _verified(
        _answer("Fewer.", None, _at("6 of 10 tests passed", "x")), Scope(2, 2, (0, 5))
    )

    assert (result.suggestions, result.dropped) == ((), 1)


def test_a_quote_found_only_inside_the_passage_is_dropped() -> None:
    document = doc(paragraph(1, "The passage says a unique thing."), paragraph(2, "Other text."))
    article, prepared = _prepared(Scope(0, 0, (0, 32)), document=document)

    result = verify(
        _answer("Fewer.", None, _at("a unique thing", "x")),
        prepared,
        article,
        [Scope(0, 0, (0, 32))],
    )

    assert (result.suggestions, result.dropped) == ((), 1)


def test_a_quote_found_once_outside_and_once_inside_the_passage_is_kept_for_the_one_outside() -> (
    None
):
    result = _verified(_answer("Fewer.", None, _at("6 of 10", "six of ten")))

    suggestion = _only(result)
    assert (suggestion.target["block_id"], suggestion.target["start"]) == ("b000000004", 9)


def test_a_quote_inside_a_block_of_a_blocks_passage_is_dropped() -> None:
    result = _verified(
        _answer("Merged.", None, _at("Latency stayed low", "x")), Scope(1, 2), instruction="Merge."
    )

    assert (result.suggestions, result.dropped) == ((), 1)


def test_a_quote_in_a_passage_of_another_group_of_the_run_is_dropped() -> None:
    result = _verified(
        _answer("Fewer.", None, _at("Latency stayed low", "x")),
        Scope(1, 1, (21, 41)),
        Scope(2, 2, (35, 53)),
    )

    assert result.suggestions == ()


def test_a_quote_in_the_same_block_but_outside_the_range_is_kept() -> None:
    result = _verified(_answer("Fewer.", None, _at("on Monday", "on the Monday run")))

    assert _only(result).target["block_id"] == "b000000002"


def test_a_quote_that_reaches_into_the_passage_is_dropped() -> None:
    result = _verified(_answer("Fewer.", None, _at("passed on Monday", "x")))

    assert result.suggestions == ()


def test_a_quote_that_is_not_in_the_article_or_spans_two_blocks_or_is_blank_is_dropped() -> None:
    result = _verified(
        _answer(
            "Fewer.",
            None,
            _at("a sentence nobody wrote", "x"),
            _at("this run. Latency stayed low.\n\nSummary", "x"),
            _at("   ", "x"),
        )
    )

    assert (result.suggestions, result.dropped) == ((), 3)


def test_a_suggestion_that_is_not_one_paragraph_or_changes_nothing_is_dropped() -> None:
    result = _verified(
        _answer(
            "Fewer.",
            None,
            _at("as noted above", "as noted\n\nabove"),
            _at("as noted above", "# as noted above"),
            _at("as noted above", "as  noted above"),
        )
    )

    assert (result.suggestions, result.dropped) == ((), 3)


def test_at_most_three_suggestions_are_kept_the_first_three() -> None:
    document = doc(
        paragraph(1, "The passage."),
        *(paragraph(number, f"Sentence {number} stands.") for number in range(2, 7)),
    )
    article, prepared = _prepared(Scope(0, 0, (0, 3)), document=document)
    items = [_at(f"Sentence {number} stands", f"Sentence {number} stays") for number in range(2, 7)]

    result = verify(_answer("A.", None, *items), prepared, article, [Scope(0, 0, (0, 3))])

    assert [item.target["quote"] for item in result.suggestions] == [
        "Sentence 2 stands",
        "Sentence 3 stands",
        "Sentence 4 stands",
    ]
    assert result.dropped == 2


def test_a_suggestion_that_overlaps_an_earlier_one_is_dropped() -> None:
    result = _verified(
        _answer(
            "Fewer.",
            None,
            _at("as noted above", "as said above"),
            _at("noted above", "said above"),
        )
    )

    assert [item.replacement for item in result.suggestions] == ["as said above"]
    assert result.dropped == 1


def test_a_suggestions_offsets_count_utf16_units() -> None:
    document = doc(paragraph(1, "The passage."), paragraph(2, "😀 see the 𐍈 line here."))
    article, prepared = _prepared(Scope(0, 0, (0, 3)), document=document)

    result = verify(
        _answer("A.", None, _at("the 𐍈 line", "the line")), prepared, article, [Scope(0, 0, (0, 3))]
    )

    target = _only(result).target
    assert (target["start"], target["end"]) == (7, 18)


# ---------------------------------------------------------------- the target


def test_the_target_of_a_range_is_the_web_anchor() -> None:
    article = Article.read(ARTICLE, (), ())

    assert target_of(article, Scope(1, 1, (21, 41)), "6 of 10 tests passed") == {
        "kind": "range",
        "block_id": "b000000002",
        "start": 21,
        "end": 41,
        "quote": "6 of 10 tests passed",
    }


def test_the_target_of_blocks_names_each_block() -> None:
    article = Article.read(ARTICLE, (), ())

    assert target_of(article, Scope(1, 2), "quote") == {
        "kind": "blocks",
        "block_ids": ["b000000002", "b000000003"],
        "quote": "quote",
    }
