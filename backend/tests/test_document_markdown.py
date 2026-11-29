"""Markdown for a block or part of one, as the model is shown it and an edit is stored."""

from __future__ import annotations

from typing import Any

import pytest

from document_helpers import block_id, claim, comment, heading, paragraph, text
from groundscribe.document.markdown import (
    block_markdown,
    is_inline,
    marked_markdown,
    range_markdown,
    split_blocks,
)

BOLD = {"type": "bold"}
ITALIC = {"type": "italic"}
CODE = {"type": "code"}


def link(href: str) -> dict[str, Any]:
    return {"type": "link", "attrs": {"href": href}}


def code_block(language: str | None, content: str) -> dict[str, Any]:
    node: dict[str, Any] = {
        "type": "codeBlock",
        "attrs": {"id": block_id(9), "language": language},
    }
    if content:
        node["content"] = [text(content)]
    return node


def _break() -> dict[str, Any]:
    return {"type": "hardBreak"}


@pytest.mark.parametrize(
    ("node", "markdown"),
    [
        (paragraph(1, "Plain words."), "Plain words."),
        (paragraph(1), ""),
        (
            paragraph(1, "a ", text("bold", BOLD), " and ", text("slanted", ITALIC)),
            "a **bold** and _slanted_",
        ),
        (paragraph(1, text("both", BOLD, ITALIC)), "**_both_**"),
        (paragraph(1, text("run()", CODE)), "`run()`"),
        (paragraph(1, text("a `tick` here", CODE)), "``a `tick` here``"),
        (
            paragraph(1, text("site", link("https://example.com/a(b)"))),
            "[site](https://example.com/a\\(b\\))",
        ),
        (
            paragraph(1, text("one ", BOLD), text("two", BOLD, ITALIC), text(" three", BOLD)),
            "**one _two_ three**",
        ),
        (heading(1, "A title", level=2), "## A title"),
        (heading(1, "Top"), "# Top"),
        (paragraph(1, "line one", _break(), "line two"), "line one\\\nline two"),
        (paragraph(1, "ends with a break", _break()), "ends with a break"),
        (
            paragraph(1, text("claimed", claim("c-1")), text(" noted", comment("m-1"))),
            "claimed noted",
        ),
    ],
)
def test_a_block_is_written_as_the_markdown_that_reads_back_as_its_text(
    node: dict[str, Any], markdown: str
) -> None:
    assert block_markdown(node) == markdown


@pytest.mark.parametrize(
    ("content", "markdown"),
    [
        ("2 * 3 = 6", "2 \\* 3 = 6"),
        ("snake_case_name", "snake_case_name"),
        ("_leading and trailing_", "\\_leading and trailing\\_"),
        ("see [1] <b>", "see \\[1\\] \\<b>"),
        ("1. not a list", "1\\. not a list"),
        ("# not a heading", "\\# not a heading"),
        ("- not a bullet", "\\- not a bullet"),
        ("> not a quote", "\\> not a quote"),
        ("Fish &amp; chips", "Fish \\&amp; chips"),
        ("Tom & Jerry", "Tom & Jerry"),
        ("back\\slash", "back\\\\slash"),
        ("tab\there", "tab&#x9;here"),
        (" leading space", "&#x20;leading space"),
    ],
)
def test_characters_that_would_start_markdown_are_escaped(content: str, markdown: str) -> None:
    assert block_markdown(paragraph(1, content)) == markdown


def test_emphasis_that_the_parser_would_not_open_is_made_to_work_by_a_character_reference() -> None:
    node = paragraph(1, text("done.", BOLD), "Next")

    assert block_markdown(node) == "**done.**&#x4E;ext"


def test_a_heading_is_one_line_and_does_not_end_in_a_closing_run_of_hashes() -> None:
    node = heading(1, "Issue #", level=2)

    assert block_markdown(node) == "## Issue \\#"


def test_a_code_block_is_fenced_with_its_language_and_a_fence_longer_than_any_run_inside() -> None:
    assert (
        block_markdown(code_block("python", "x = 1\nprint(x)")) == "```python\nx = 1\nprint(x)\n```"
    )
    assert block_markdown(code_block(None, "a ``` b")) == "````\na ``` b\n````"
    assert block_markdown(code_block("bad lang`", "x")) == "```\nx\n```"
    assert block_markdown(code_block(None, "")) == "```\n```"


def test_a_range_is_the_markdown_of_only_the_text_between_the_offsets() -> None:
    node = paragraph(1, "Lead ", text("bold part", BOLD), " tail")

    assert range_markdown(node, 5, 14) == "**bold part**"
    assert range_markdown(node, 7, 11) == "**ld p**"
    assert range_markdown(node, 0, 5) == "Lead "
    assert range_markdown(node, 3, 8) == "d **bol**"


def test_a_range_counts_utf16_units() -> None:
    node = paragraph(1, "😀 ", text("𐍈x", BOLD), " end")

    assert range_markdown(node, 3, 6) == "**𐍈x**"


def test_a_range_in_a_code_block_is_its_text() -> None:
    assert range_markdown(code_block(None, "a_b *c*"), 2, 7) == "b *c*"


def test_a_range_may_cut_a_hard_break() -> None:
    node = paragraph(1, "one", _break(), "two")

    assert range_markdown(node, 0, 7) == "one\\\ntwo"
    assert range_markdown(node, 4, 7) == "two"


def test_the_marked_passage_is_wrapped_in_its_tags_inside_the_emphasis_open_there() -> None:
    node = paragraph(1, "Intro ", text("bold words", BOLD), " and more.")

    assert (
        marked_markdown(node, 6, 16, "<passage>", "</passage>")
        == "Intro **<passage>bold words</passage>** and more."
    )
    assert (
        marked_markdown(node, 8, 12, "<passage>", "</passage>")
        == "Intro **bo<passage>ld w</passage>ords** and more."
    )


def test_a_passage_may_end_a_block_or_start_it() -> None:
    node = paragraph(1, "Whole sentence.")

    assert marked_markdown(node, 0, 5, "[", "]") == "[Whole] sentence."
    assert marked_markdown(node, 6, 15, "[", "]") == "Whole [sentence.]"


def test_a_passage_in_a_heading_and_in_a_code_block_keeps_their_form() -> None:
    assert marked_markdown(heading(1, "A title", level=2), 2, 7, "[", "]") == "## A [title]"
    assert marked_markdown(code_block("sh", "ls -la"), 3, 6, "[", "]") == "```sh\nls [-la]\n```"


@pytest.mark.parametrize(
    "markdown",
    [
        "",
        "One sentence with **bold**, _slant_ and `code`.",
        "a\\\nb",
        "1\\. escaped",
        "\\# escaped",
    ],
)
def test_content_of_one_paragraph_is_inline(markdown: str) -> None:
    assert is_inline(markdown)


@pytest.mark.parametrize(
    "markdown",
    [
        "one\n\ntwo",
        "one\n  \ntwo",
        "# A heading",
        "## A heading\ntext",
        "text\n- item",
        "* item",
        "+ item",
        "1. item",
        "2) item",
        "> quoted",
        "```\ncode\n```",
        "~~~",
        "---",
        "***",
        "   - indented item",
        "Title\n==",
        "Title\n===",
        "Title\n--",
        "Title\n- ",
        "    code",
        "\tcode",
    ],
)
def test_anything_that_opens_a_block_is_not_inline(markdown: str) -> None:
    assert not is_inline(markdown)


@pytest.mark.parametrize(
    ("markdown", "blocks"),
    [
        ("", []),
        ("\n\n", []),
        ("one", ["one"]),
        ("one\ntwo", ["one\ntwo"]),
        ("one\n\ntwo\n\n\n\nthree\n", ["one", "two", "three"]),
        ("one\r\n\r\ntwo", ["one", "two"]),
        ("a\n\n```py\nx = 1\n\ny = 2\n```\n\nb", ["a", "```py\nx = 1\n\ny = 2\n```", "b"]),
        ("~~~\n\n~~~\n\nafter", ["~~~\n\n~~~", "after"]),
    ],
)
def test_markdown_is_cut_into_blocks_at_blank_lines_outside_a_code_fence(
    markdown: str, blocks: list[str]
) -> None:
    assert split_blocks(markdown) == blocks


def test_a_range_keeps_the_spaces_at_its_ends_as_they_are() -> None:
    node = paragraph(1, "The ", text("black cat ", BOLD), "sat. ")

    assert range_markdown(node, 3, 14) == " **black cat&#x20;**"
    assert range_markdown(node, 4, 14) == "**black cat&#x20;**"
    assert range_markdown(node, 14, 19) == "sat. "
    assert block_markdown(paragraph(1, " a ")) == "&#x20;a&#x20;"
    assert range_markdown(paragraph(1, "a\u00a0b "), 0, 4) == "a&#xA0;b "
