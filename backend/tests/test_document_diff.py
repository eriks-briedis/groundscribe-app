"""The diff between two documents: which blocks changed, and which words in them."""

from __future__ import annotations

import itertools
import random
import time

import pytest

from document_helpers import block_id, cell_id, doc, heading, paragraph, table, text
from groundscribe.document import Document, blocks
from groundscribe.document import diff as diff_module
from groundscribe.document.diff import (
    WORD_DIFF_BUDGET,
    BlockDiff,
    Change,
    DocumentDiff,
    Granularity,
    Op,
    diff,
    tokenise,
)

WORDS = ("alpha", "beta", "gamma", "delta", "six", "ten", "tests", "passed", "failed", "the")


def _shape(found: DocumentDiff) -> list[tuple[str, str]]:
    return [(block.change.value, block.block_id) for block in found.blocks]


def _segments(block: BlockDiff) -> list[tuple[str, str]]:
    return [(segment.op.value, segment.text) for segment in block.segments]


def _side(block: BlockDiff, dropped: Op) -> str:
    return "".join(segment.text for segment in block.segments if segment.op is not dropped)


def test_identical_documents_are_all_unchanged() -> None:
    document = doc(heading(1, "Title"), paragraph(2, "Body text."), paragraph(3))

    found = diff(document, document)

    assert found.granularity is Granularity.WORD
    assert (found.words_added, found.words_removed) == (0, 0)
    assert [block.change for block in found.blocks] == [Change.UNCHANGED] * 3
    assert _segments(found.blocks[1]) == [("equal", "Body text.")]
    assert found.blocks[2].segments == ()


def test_an_edited_block_is_changed_with_the_words_that_differ() -> None:
    old = doc(paragraph(1, "We moved the suite. 6 of 10 tests passed."))
    new = doc(paragraph(1, "We moved the suite. 9 of 10 tests passed."))

    (block,) = diff(old, new).blocks

    assert (block.change, block.block_type, block.block_id) == (
        Change.CHANGED,
        "paragraph",
        block_id(1),
    )
    assert _segments(block) == [
        ("equal", "We moved the suite. "),
        ("delete", "6 "),
        ("insert", "9 "),
        ("equal", "of 10 tests passed."),
    ]


def test_a_rewritten_phrase_reads_as_one_change_not_word_space_word() -> None:
    old = doc(paragraph(1, "a decent first result today"))
    new = doc(paragraph(1, "a truly awful outcome today"))

    (block,) = diff(old, new).blocks

    assert _segments(block) == [
        ("equal", "a "),
        ("delete", "decent first result "),
        ("insert", "truly awful outcome "),
        ("equal", "today"),
    ]


def test_inserted_and_deleted_words_keep_their_spacing() -> None:
    old = doc(paragraph(1, "The reranker was off for this run."))
    new = doc(paragraph(1, "The reranker was switched off for this."))

    (block,) = diff(old, new).blocks

    assert _segments(block) == [
        ("equal", "The reranker was "),
        ("insert", "switched "),
        ("equal", "off for "),
        ("delete", "this run"),
        ("insert", "this"),
        ("equal", "."),
    ]


def test_an_inserted_block_is_added_in_its_place() -> None:
    old = doc(paragraph(1, "First."), paragraph(2, "Last."))
    new = doc(paragraph(1, "First."), paragraph(3, "A new middle."), paragraph(2, "Last."))

    found = diff(old, new)

    assert _shape(found) == [
        ("unchanged", block_id(1)),
        ("added", block_id(3)),
        ("unchanged", block_id(2)),
    ]
    assert _segments(found.blocks[1]) == [("insert", "A new middle.")]
    assert (found.words_added, found.words_removed) == (3, 0)


def test_a_deleted_block_is_removed_after_the_block_it_followed() -> None:
    old = doc(paragraph(1, "First."), paragraph(2, "Cut this one."), paragraph(3, "Last."))
    new = doc(paragraph(1, "First."), paragraph(3, "Last."))

    found = diff(old, new)

    assert _shape(found) == [
        ("unchanged", block_id(1)),
        ("removed", block_id(2)),
        ("unchanged", block_id(3)),
    ]
    assert _segments(found.blocks[1]) == [("delete", "Cut this one.")]
    assert (found.words_added, found.words_removed) == (0, 3)


def test_blocks_removed_from_the_top_come_first() -> None:
    old = doc(paragraph(1, "Old opening."), paragraph(2, "Second old."), paragraph(3, "Kept."))
    new = doc(paragraph(3, "Kept."))

    assert _shape(diff(old, new)) == [
        ("removed", block_id(1)),
        ("removed", block_id(2)),
        ("unchanged", block_id(3)),
    ]


def test_a_block_carried_elsewhere_is_moved_and_its_neighbours_are_not() -> None:
    old = doc(paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "three"), paragraph(4, "four"))
    new = doc(paragraph(4, "four"), paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "three"))

    found = diff(old, new)

    assert _shape(found) == [
        ("moved", block_id(4)),
        ("unchanged", block_id(1)),
        ("unchanged", block_id(2)),
        ("unchanged", block_id(3)),
    ]
    assert (found.words_added, found.words_removed) == (0, 0)


def test_a_block_moved_and_edited_is_moved_with_its_edit_in_the_segments() -> None:
    old = doc(paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "the third point"))
    new = doc(paragraph(3, "the last point"), paragraph(1, "one"), paragraph(2, "two"))

    found = diff(old, new)

    assert found.blocks[0].change is Change.MOVED
    assert _segments(found.blocks[0]) == [
        ("equal", "the "),
        ("delete", "third "),
        ("insert", "last "),
        ("equal", "point"),
    ]


def test_a_paragraph_made_a_heading_is_changed_though_its_text_is_not() -> None:
    old = doc(paragraph(1, "What went wrong"))
    new = doc(heading(1, "What went wrong", level=2))

    (block,) = diff(old, new).blocks

    assert (block.change, block.block_type) == (Change.CHANGED, "heading")
    assert _segments(block) == [("equal", "What went wrong")]


def test_blocks_are_paired_by_id_before_anything_else() -> None:
    """Two blocks swap their text: the ids say each was rewritten, not that they moved."""
    old = doc(paragraph(1, "The first statement here."), paragraph(2, "Another one entirely."))
    new = doc(paragraph(1, "Another one entirely."), paragraph(2, "The first statement here."))

    assert _shape(diff(old, new)) == [("changed", block_id(1)), ("changed", block_id(2))]


def test_the_same_text_under_new_ids_is_unchanged() -> None:
    """A document imported again gets new ids; its text did not change."""
    old = doc(heading(1, "Title"), paragraph(2, "Same."), paragraph(3, "Same."), paragraph(4))
    new = doc(heading(11, "Title"), paragraph(12, "Same."), paragraph(13, "Same."), paragraph(14))

    found = diff(old, new)

    assert _shape(found) == [
        ("unchanged", block_id(11)),
        ("unchanged", block_id(12)),
        ("unchanged", block_id(13)),
        ("unchanged", block_id(14)),
    ]


def test_an_edited_block_under_a_new_id_is_paired_by_likeness() -> None:
    old = doc(
        paragraph(1, "Latency stayed under 200 ms at the 95th percentile."),
        paragraph(2, "The suite counted the easy wins and hid four failures."),
    )
    new = doc(
        paragraph(11, "The suite counted the easy wins and hid five failures."),
        paragraph(12, "Latency stayed under 250 ms at the 95th percentile."),
        paragraph(13, "An unrelated closing remark about chunk overlap."),
    )

    found = diff(old, new)

    assert _shape(found) == [
        ("moved", block_id(11)),
        ("changed", block_id(12)),
        ("added", block_id(13)),
    ]
    assert ("delete", "200 ") in _segments(found.blocks[1])
    assert (found.words_added, found.words_removed) == (9, 2)


def test_blocks_that_share_only_spaces_and_full_stops_are_not_paired() -> None:
    old = doc(paragraph(1, "Goes away."), paragraph(2, "..."))
    new = doc(paragraph(3, "Brand new."), paragraph(4, "!!!"))

    assert _shape(diff(old, new)) == [
        ("removed", block_id(1)),
        ("removed", block_id(2)),
        ("added", block_id(3)),
        ("added", block_id(4)),
    ]


def test_likeness_is_not_tried_when_too_many_blocks_are_left_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = doc(paragraph(1, "The suite counted the easy wins and hid four failures."))
    new = doc(paragraph(2, "The suite counted the easy wins and hid five failures."))
    monkeypatch.setattr(diff_module, "SIMILARITY_MAX_PAIRS", 0)

    assert _shape(diff(old, new)) == [("removed", block_id(1)), ("added", block_id(2))]


def test_a_very_large_document_is_compared_block_by_block_and_says_so(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = doc(paragraph(1, "Kept as it is."), paragraph(2, "6 of 10 tests passed."))
    new = doc(paragraph(1, "Kept as it is."), paragraph(2, "9 of 10 tests passed."))
    monkeypatch.setattr(diff_module, "WORD_DIFF_MAX_CHARS", 20)

    found = diff(old, new)

    assert found.granularity is Granularity.BLOCK
    assert _shape(found) == [("unchanged", block_id(1)), ("changed", block_id(2))]
    assert _segments(found.blocks[1]) == [
        ("delete", "6 of 10 tests passed."),
        ("insert", "9 of 10 tests passed."),
    ]
    assert (found.words_added, found.words_removed) == (5, 5)


def test_a_real_article_is_well_inside_the_word_by_word_limit() -> None:
    article = doc(*(paragraph(number, "word " * 200) for number in range(40)))

    assert diff(article, article).granularity is Granularity.WORD


def _random_document(rng: random.Random, first_id: int) -> Document:
    return doc(
        *(
            paragraph(
                first_id + number,
                " ".join(rng.choice(WORDS) for _ in range(rng.randrange(0, 12))) or "x",
            )
            for number in range(rng.randrange(1, 8))
        )
    )


def _edited(rng: random.Random, document: Document) -> Document:
    """The document with blocks dropped, reordered, rewritten, added and re-identified."""
    kept = [block for block in document["content"] if rng.random() > 0.2]
    rng.shuffle(kept)
    edited = []
    for number, block in enumerate(kept):
        words = block["content"][0]["text"].split()
        if rng.random() < 0.5:
            words[rng.randrange(len(words))] = rng.choice(WORDS)
        ident = 500 + number if rng.random() < 0.3 else int(block["attrs"]["id"][1:])
        edited.append(paragraph(ident, " ".join(words)))
    edited.append(paragraph(900, "an added closing block"))
    return doc(*edited)


def test_on_any_pair_of_documents_the_segments_rebuild_both_texts() -> None:
    rng = random.Random(20260304)
    for _ in range(200):
        old = _random_document(rng, first_id=1)
        new = _edited(rng, old)
        old_text = {block.id: block.text for block in blocks(old)}
        new_text = {block.id: block.text for block in blocks(new)}

        found = diff(old, new)

        present = [block for block in found.blocks if block.change is not Change.REMOVED]
        assert [block.block_id for block in present] == list(new_text)
        assert all(_side(block, Op.DELETE) == new_text[block.block_id] for block in present)
        removed = [block for block in found.blocks if block.change is Change.REMOVED]
        assert all(_side(block, Op.INSERT) == old_text[block.block_id] for block in removed)
        assert sorted(_side(block, Op.INSERT) for block in found.blocks if _is_old(block)) == (
            sorted(old_text.values())
        )
        for block in found.blocks:
            ops = [segment.op for segment in block.segments]
            assert all(segment.text for segment in block.segments)
            assert all(first != second for first, second in itertools.pairwise(ops))


def _is_old(block: BlockDiff) -> bool:
    return block.change is not Change.ADDED


# ---------------------------------------------------------------- bounded cost


def _long_paragraph(number: int, words: int, *, every: int | None = None) -> dict[str, object]:
    """``words`` distinct words; with ``every``, each that-numbered word is replaced."""
    return paragraph(
        number,
        " ".join(
            f"edit{index}" if every and index % every == 0 else f"word{index}"
            for index in range(words)
        ),
    )


def test_a_two_thousand_word_paragraph_with_many_edits_is_compared_at_once_and_coarsely() -> None:
    old = doc(_long_paragraph(1, 2000))
    new = doc(_long_paragraph(1, 2000, every=7))

    started = time.perf_counter()
    found = diff(old, new)
    elapsed = time.perf_counter() - started

    (block,) = found.blocks
    assert elapsed < 1
    assert (block.change, block.coarse) == (Change.CHANGED, True)
    assert [segment.op for segment in block.segments] == [Op.DELETE, Op.INSERT]
    assert _side(block, Op.INSERT) == blocks(old)[0].text
    assert _side(block, Op.DELETE) == blocks(new)[0].text
    assert (found.words_added, found.words_removed) == (2000, 2000)


def test_a_six_hundred_word_paragraph_with_a_dozen_edits_is_still_compared_by_word() -> None:
    old = doc(_long_paragraph(1, 600))
    new = doc(_long_paragraph(1, 600, every=50))

    (block,) = diff(old, new).blocks

    assert block.coarse is False
    assert [segment.op for segment in block.segments].count(Op.INSERT) == 12
    assert _side(block, Op.INSERT) == blocks(old)[0].text


def test_the_budget_is_on_the_product_of_the_two_token_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = doc(paragraph(1, "one two three"))
    new = doc(paragraph(1, "one two four"))
    monkeypatch.setattr(diff_module, "WORD_DIFF_BUDGET", 9)
    assert diff(old, new).blocks[0].coarse is False

    monkeypatch.setattr(diff_module, "WORD_DIFF_BUDGET", 8)
    assert diff(old, new).blocks[0].coarse is True


def test_the_budget_is_a_million_token_pairs() -> None:
    assert WORD_DIFF_BUDGET == 1_000_000


def test_blocks_too_big_to_compare_are_not_matched_by_likeness(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = doc(paragraph(1, "The suite counted the easy wins and hid four failures."))
    new = doc(paragraph(2, "The suite counted the easy wins and hid five failures."))
    monkeypatch.setattr(diff_module, "WORD_DIFF_BUDGET", 10)

    assert _shape(diff(old, new)) == [("removed", block_id(1)), ("added", block_id(2))]


@pytest.mark.parametrize(
    "words",
    [
        "",
        "plain words here",
        "  leading and trailing  ",
        "tabs\tand\nnewlines \n\n and \u00a0no-break",
        "punctuation, (like) this -- and... that!",
        "naïve café 数据 \U0001d518nicode",
    ],
)
def test_joined_tokens_are_the_text_and_whitespace_follows_its_word(words: str) -> None:
    pieces = tokenise(words)

    assert "".join(pieces) == words
    assert all(not piece[0].isspace() for piece in pieces[1:])


def test_repeated_spaces_are_not_a_token_of_their_own() -> None:
    assert tokenise("a b  c") == ["a ", "b  ", "c"]


# ---------------------------------------------------------------- formatting and structure


def _kinds_of(found: DocumentDiff) -> list[tuple[str, bool]]:
    return [(block.change.value, block.format_changed) for block in found.blocks]


def _with_marks(number: int, content: str, *marks: dict[str, object]) -> dict[str, object]:
    return paragraph(number, text(content, *marks))


def test_a_new_heading_level_is_a_format_change_and_carries_the_levels() -> None:
    old = doc(heading(1, "Results", level=2))
    new = doc(heading(1, "Results", level=3))

    found = diff(old, new)

    (block,) = found.blocks
    assert (block.change, block.format_changed, block.level, block.depth) == (
        Change.CHANGED,
        True,
        3,
        0,
    )
    assert _segments(block) == [("equal", "Results")]
    assert (found.identical, found.only_formatting) == (False, True)


def test_a_paragraph_wrapped_in_a_quotation_is_a_format_change_by_depth() -> None:
    old = doc(paragraph(1, "Quote me."))
    new = doc({"type": "blockquote", "content": [paragraph(1, "Quote me.")]})

    found = diff(old, new)

    (block,) = found.blocks
    assert (block.change, block.format_changed, block.level, block.depth) == (
        Change.CHANGED,
        True,
        None,
        1,
    )
    assert (found.identical, found.only_formatting) == (False, True)


def test_a_list_made_deeper_is_a_format_change() -> None:
    def item(number: int, *children: dict[str, object]) -> dict[str, object]:
        return {"type": "listItem", "content": [paragraph(number, f"Item {number}"), *children]}

    old = doc({"type": "bulletList", "content": [item(1), item(2)]})
    new = doc(
        {"type": "bulletList", "content": [item(1, {"type": "bulletList", "content": [item(2)]})]}
    )

    found = diff(old, new)

    assert _kinds_of(found) == [("unchanged", False), ("changed", True)]
    assert [block.depth for block in found.blocks] == [2, 4]
    assert (found.identical, found.only_formatting) == (False, True)


def test_a_removed_heading_keeps_the_older_levels() -> None:
    old = doc(heading(1, "Gone", level=2), paragraph(2, "Stays."))
    new = doc(paragraph(2, "Stays."))

    removed = diff(old, new).blocks[0]

    assert (removed.change, removed.level, removed.format_changed) == (Change.REMOVED, 2, False)


@pytest.mark.parametrize(
    ("old_marks", "new_marks"),
    [
        ([], [{"type": "bold"}]),
        ([{"type": "bold"}], [{"type": "italic"}]),
        (
            [{"type": "link", "attrs": {"href": "https://example.com/a"}}],
            [{"type": "link", "attrs": {"href": "https://example.com/b"}}],
        ),
    ],
    ids=["bold", "italic-for-bold", "link-target"],
)
def test_a_mark_changed_on_the_same_text_is_only_formatting(
    old_marks: list[dict[str, object]], new_marks: list[dict[str, object]]
) -> None:
    old = doc(_with_marks(1, "Read the docs.", *old_marks))
    new = doc(_with_marks(1, "Read the docs.", *new_marks))

    found = diff(old, new)

    assert _kinds_of(found) == [("unchanged", False)]
    assert (found.identical, found.only_formatting) == (False, True)


def test_a_horizontal_rule_added_is_only_formatting() -> None:
    old = doc(paragraph(1, "Above."), paragraph(2, "Below."))
    new = doc(paragraph(1, "Above."), {"type": "horizontalRule"}, paragraph(2, "Below."))

    found = diff(old, new)

    assert (found.identical, found.only_formatting) == (False, True)


def test_a_list_changed_from_bullets_to_numbers_is_only_formatting() -> None:
    def items(kind: str) -> dict[str, object]:
        content = [{"type": "listItem", "content": [paragraph(1, "First step.")]}]
        return {"type": kind, "content": content}

    found = diff(doc(items("bulletList")), doc(items("orderedList")))

    assert (found.identical, found.only_formatting) == (False, True)


def test_identical_documents_are_identical_and_not_only_formatting() -> None:
    document = doc(heading(1, "Title"), paragraph(2, "Body text."))

    found = diff(document, doc(heading(1, "Title"), paragraph(2, "Body text.")))

    assert (found.identical, found.only_formatting) == (True, False)


def test_a_text_edit_is_neither_identical_nor_only_formatting() -> None:
    found = diff(doc(paragraph(1, "6 of 10.")), doc(paragraph(1, "9 of 10.")))

    assert (found.identical, found.only_formatting) == (False, False)


@pytest.mark.parametrize(
    "new",
    [
        doc(paragraph(1, "Same."), paragraph(2, "Extra.")),
        doc(),
    ],
    ids=["a block added", "a block removed"],
)
def test_an_added_or_removed_block_is_not_only_formatting(new: Document) -> None:
    found = diff(doc(paragraph(1, "Same.")), new)

    assert found.only_formatting is False


def test_a_moved_block_is_not_only_formatting() -> None:
    old = doc(paragraph(1, "one"), paragraph(2, "two"), paragraph(3, "three"))
    new = doc(paragraph(3, "three"), paragraph(1, "one"), paragraph(2, "two"))

    assert diff(old, new).only_formatting is False


def test_a_text_edit_together_with_a_format_change_is_not_only_formatting() -> None:
    found = diff(doc(paragraph(1, "6 of 10.")), doc(heading(1, "9 of 10.", level=2)))

    assert (found.blocks[0].format_changed, found.only_formatting) == (True, False)


def test_an_edited_cell_is_one_changed_block_among_unchanged_ones() -> None:
    old = doc(table(1, ["Suite", "Passed"], ["retrieval-v2", "6 of 10"]))
    new = doc(table(1, ["Suite", "Passed"], ["retrieval-v2", "7 of 10"]))

    found = diff(old, new)

    assert [(block.change.value, block.block_type) for block in found.blocks] == [
        ("unchanged", "tableHeader"),
        ("unchanged", "tableHeader"),
        ("unchanged", "tableCell"),
        ("changed", "tableCell"),
    ]
    assert found.blocks[3].block_id == cell_id(1, 1, 1)
    assert _segments(found.blocks[3]) == [("delete", "6 "), ("insert", "7 "), ("equal", "of 10")]
    assert (found.words_added, found.words_removed) == (1, 1)


def test_a_row_added_to_a_table_is_its_cells_added() -> None:
    old = doc(table(1, ["Suite"], ["a"]))
    new = doc(table(1, ["Suite"], ["a"], ["b"]))

    found = diff(old, new)

    assert _shape(found) == [
        ("unchanged", cell_id(1, 0, 0)),
        ("unchanged", cell_id(1, 1, 0)),
        ("added", cell_id(1, 2, 0)),
    ]


def test_a_table_removed_is_all_its_cells_removed() -> None:
    old = doc(paragraph(1, "Above."), table(1, ["Suite"], ["a"]))
    new = doc(paragraph(1, "Above."))

    found = diff(old, new)

    assert [(block.change.value, block.block_type) for block in found.blocks] == [
        ("unchanged", "paragraph"),
        ("removed", "tableHeader"),
        ("removed", "tableCell"),
    ]


def test_a_table_aligned_differently_or_unlinked_is_only_formatting() -> None:
    old = doc(table(1, ["A", "B"], ["x", "y"], align=[None, None]))
    new = doc(table(1, ["A", "B"], ["x", "y"], align=["left", "right"]))

    found = diff(old, new)

    assert {block.change for block in found.blocks} == {Change.UNCHANGED}
    assert (found.identical, found.only_formatting) == (False, True)


def test_two_rows_that_swap_places_are_moved() -> None:
    old = doc(table(1, ["A"], ["x"], ["y"]))
    swapped = table(1, ["A"], ["y"], ["x"])
    for cell, wanted in zip(swapped["content"][1:], (2, 1), strict=True):
        cell["content"][0]["attrs"]["id"] = cell_id(1, wanted, 0)

    found = diff(old, doc(swapped))

    assert Change.MOVED in {block.change for block in found.blocks}
    assert not found.only_formatting
