"""Quoted text that must not pass for the prompt's own tags."""

from __future__ import annotations

from groundscribe.prompts.delimiters import JOINER, attribute, defuse, restore


def test_the_tags_named_are_made_harmless_opening_and_closing_alike() -> None:
    text = "a <source name='x'> b </source> c <SOURCE> d </Source>"

    defused = defuse(text, "source")

    assert "<source" not in defused.lower().replace(f"<{JOINER}source", "")
    assert defused.count(JOINER) == 4
    assert restore(defused, "source") == text


def test_other_tags_and_longer_names_are_left_alone() -> None:
    text = "<sourcery> <b>bold</b> a < b <source-code>"

    # ``-`` ends a word, so a tag named ``source-code`` is not ``source``.
    assert defuse(text, "source") == text.replace("<source-code>", f"<{JOINER}source-code>")


def test_what_was_never_defused_is_not_changed_by_restoring() -> None:
    assert restore("<source> and <passage>", "source") == "<source> and <passage>"


def test_a_name_is_one_plain_line_that_cannot_end_its_attribute() -> None:
    assert attribute('a "b"\n<c>\td') == "a b c d"
