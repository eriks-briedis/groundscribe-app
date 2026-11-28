"""Sentence, paragraph and word counting."""

from __future__ import annotations

from groundscribe.prose import (
    paragraphs,
    prose_only,
    readable,
    sentences,
    without_code,
    word_counts,
)

BODY = """<!-- a note for editors -->
# Title

First sentence. Second one, with `inline_code` in it!

```python
x = 1. y = 2.
```

- a list item
> a quote

A closing paragraph.
"""


def test_fenced_code_is_removed_and_inline_code_survives() -> None:
    assert "x = 1" not in without_code(BODY)
    assert "`inline_code`" in without_code(BODY)


def test_prose_only_drops_inline_code_too() -> None:
    assert "inline_code" not in prose_only(BODY)


def test_readable_drops_headings_and_comments() -> None:
    text = readable(BODY)
    assert "Title" not in text
    assert "a note for editors" not in text
    assert "First sentence." in text


def test_sentences_split_on_terminal_punctuation() -> None:
    assert sentences("One. Two! Three?  ") == ["One.", "Two!", "Three?"]


def test_a_sentence_quoted_whole_still_ends_at_its_full_stop() -> None:
    assert sentences('She said: "I stopped." Then she left.') == [
        'She said: "I stopped."',
        "Then she left.",
    ]


def test_paragraphs_exclude_headings_lists_and_quotes() -> None:
    assert paragraphs(readable(BODY)) == [
        "First sentence. Second one, with   in it!",
        "A closing paragraph.",
    ]


def test_word_counts_count_whitespace_separated_words() -> None:
    assert word_counts(["one two", "a well-known three"]) == [2, 3]
