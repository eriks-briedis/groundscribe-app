"""Markdown for a block or part of one, as the model is shown it and an edit is stored."""

from __future__ import annotations

from typing import Any

import pytest

from document_helpers import (
    CASES,
    block_id,
    claim,
    comment,
    doc,
    fixture_document,
    heading,
    paragraph,
    table,
    text,
)
from groundscribe.document.markdown import (
    block_markdown,
    document_markdown,
    is_inline,
    marked_markdown,
    range_markdown,
    split_blocks,
    table_markdown,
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
    assert block_markdown(code_block("||", "x")) == "```\nx\n```"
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


# ---------------------------------------------------------------- the whole article


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_fixture_documents_are_written_as_the_web_app_writes_them(name: str) -> None:
    """``expected.markdown`` of each fixture is what the web app's exporter writes for it."""
    assert document_markdown(fixture_document(name)) == CASES[name]["expected"]["markdown"]


def _link(href: str) -> dict[str, Any]:
    return {"type": "link", "attrs": {"href": href}}


def _rule() -> dict[str, Any]:
    return {"type": "horizontalRule"}


def _item(*content: dict[str, Any]) -> dict[str, Any]:
    return {"type": "listItem", "content": list(content)}


def _bullets(*items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "bulletList", "content": list(items)}


def _numbered(start: int, *items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "orderedList", "attrs": {"start": start}, "content": list(items)}


def _quote(*content: dict[str, Any]) -> dict[str, Any]:
    return {"type": "blockquote", "content": list(content)}


def _p(*content: str | dict[str, Any]) -> dict[str, Any]:
    return paragraph(1, *content)


#: Documents with what the web app writes for each, taken from its exporter.
WHOLE_ARTICLES: list[tuple[str, list[dict[str, Any]], str]] = [
    (
        "a bracketed marker is left readable only where nothing could take it for a link",
        [
            _p("Intro [TODO: the figure] end."),
            _p("[TODO: a]", text(" b", BOLD)),
            _p("see [TODO: x](y) done"),
            _p("a [TODO: x] (y)"),
            _p("![TODO: x]"),
            _p("[TODO: x [y]]"),
            _p("[TODO: link ", text("bold", BOLD), "]"),
            _p("[TODO: ", text("in link", link("https://e.com")), "]"),
            heading(2, "[TODO: heading]", level=2),
        ],
        "Intro [TODO: the figure] end.\n\n\\[TODO: a\\]**&#x20;b**\n\nsee \\[TODO: x\\](y) done\n\n"
        "a [TODO: x] (y)\n\n!\\[TODO: x\\]\n\n\\[TODO: x \\[y\\]\\]\n\n"
        "\\[TODO: link **bold**\\]\n\n\\[TODO: [in link](https://e.com)\\]\n\n"
        "## \\[TODO: heading\\]\n",
    ),
    (
        "lists change their delimiter so that neighbours do not merge",
        [
            _bullets(_item(_p("a")), _item(_p("b"))),
            _bullets(_item(_p("c"))),
            _numbered(1, _item(_p("one")), _item(_p("two"))),
            _numbered(1, _item(_p("three"))),
            _numbered(5, _item(_p("five"), _p("more")), _item(_p("six"))),
        ],
        "- a\n- b\n\n* c\n\n1. one\n2. two\n\n1) three\n\n5. five\n\n   more\n\n6. six\n",
    ),
    (
        "nested lists are written by the width of their marker",
        [
            _bullets(
                _item(_p("a"), _bullets(_item(_p("b"), _bullets(_item(_p("c")))))), _item(_p("d"))
            )
        ],
        "- a\n  - b\n    - c\n- d\n",
    ),
    (
        "a nested list that cannot interrupt a paragraph loosens its list",
        [
            _bullets(_item(_p("first")), _item(_p("second"), _numbered(3, _item(_p("third"))))),
            _numbered(
                1,
                _item(_p("a"), _bullets(_item(_p("b")))),
                _item(_p("c"), _numbered(1, _item(_p("d")))),
            ),
        ],
        "- first\n\n- second\n\n  3. third\n\n1. a\n   - b\n2. c\n   1. d\n",
    ),
    (
        "items hold any blocks; a rule beside a marker is drawn with underscores",
        [
            _bullets(
                _item(_p("a"), code_block("py", "x = 1"), _p("tail")),
                _item(_p("x"), heading(1, "head", level=2), _rule()),
                _item(_p(), _quote(_p("q"))),
                _item(_p(), _rule()),
                _item(_p()),
            )
        ],
        "- a\n\n  ```py\n  x = 1\n  ```\n\n  tail\n\n- x\n\n  ## head\n\n  ---\n\n"
        "- > q\n\n- ___\n\n-\n",
    ),
    (
        "quotations nest and hold lists, rules and code",
        [
            _quote(_p("a"), _p("b"), _quote(_p("nested"), _bullets(_item(_p("li"))))),
            _quote(_p()),
            _quote(code_block(None, "x\n\ny")),
            _quote(_rule(), _p("after")),
        ],
        "> a\n>\n> b\n>\n> > nested\n> >\n> > - li\n\n>\n\n> ```\n> x\n>\n> y\n> ```\n\n"
        "> ---\n>\n> after\n",
    ),
    (
        "an empty paragraph is not written, nor a break at its end; a heading is a line",
        [
            _p(),
            _p("a"),
            _p(),
            _p(_break()),
            _p(_break(), "x", _break()),
            _p("a", _break(), _break(), "b"),
            {"type": "heading", "attrs": {"id": block_id(1), "level": 3}},
            code_block("rs", ""),
            _p(" "),
            _p("  lead", _break(), "trail  "),
        ],
        "a\n\n\\\nx\n\na\\\n\\\nb\n\n###\n\n```rs\n```\n\n&#x20;\n\n&#x20; lead\\\ntrail &#x20;\n",
    ),
    (
        "a code fence is longer than any run of backticks inside; a bad language is dropped",
        [
            code_block("c++", "a\n```\nb"),
            code_block("bad lang", ""),
            code_block(None, "````x"),
            code_block("ts", "line\n\n\nline"),
        ],
        "````c++\na\n```\nb\n````\n\n```\n```\n\n`````\n````x\n`````\n\n```ts\nline\n\n\nline\n```\n",
    ),
    (
        "a line that would start a block is escaped",
        [
            _p("# not a heading"),
            _p("1. not a list"),
            _p("- not a list"),
            _p("> not a quote"),
            _p("---"),
            _p("==="),
            _p("~~~"),
            _p("2) x"),
            _p("a", _break(), "# b"),
        ],
        "\\# not a heading\n\n1\\. not a list\n\n\\- not a list\n\n\\> not a quote\n\n\\---\n\n"
        "\\===\n\n\\~~~\n\n2\\) x\n\na\\\n\\# b\n",
    ),
    (
        "rules, and lists either side of an empty paragraph",
        [
            _rule(),
            _rule(),
            _bullets(_item(_p(), _rule())),
            _bullets(_item(_p("a"))),
            _p("x"),
            _rule(),
            _bullets(_item(_p("a"))),
            _p(),
            _bullets(_item(_p("b"))),
            _numbered(1, _item(_p("c"))),
            _p(),
            _numbered(1, _item(_p("d"))),
        ],
        "---\n\n---\n\n- ___\n\n* a\n\nx\n\n---\n\n- a\n\n* b\n\n1. c\n\n1) d\n",
    ),
]


@pytest.mark.parametrize(
    ("blocks", "markdown"),
    [(blocks, markdown) for _, blocks, markdown in WHOLE_ARTICLES],
    ids=[name for name, _, _ in WHOLE_ARTICLES],
)
def test_a_whole_article_is_written_as_the_web_app_writes_it(
    blocks: list[dict[str, Any]], markdown: str
) -> None:
    assert document_markdown(doc(*blocks)) == markdown


# ---------------------------------------------------------------- tables


def _cell_of(table_node: dict[str, Any], row: int, column: int) -> dict[str, Any]:
    cell: dict[str, Any] = table_node["content"][row]["content"][column]
    return cell


def test_a_table_is_a_pipe_table_with_its_alignments_in_the_delimiter_row() -> None:
    node = table(
        1,
        ["Suite", "Passed", "Seen", "Notes"],
        ["retrieval-v2", "6", "10", "off"],
        ["retrieval-v3", "10", "10", ""],
        align=["left", "right", "center", None],
    )

    assert table_markdown(node) == (
        "| Suite | Passed | Seen | Notes |\n"
        "| :--- | ---: | :---: | --- |\n"
        "| retrieval-v2 | 6 | 10 | off |\n"
        "| retrieval-v3 | 10 | 10 |  |"
    )


def test_a_table_without_alignments_is_written_as_if_none_were_set() -> None:
    node = table(1, ["A", "B"], ["x", "y"])
    del node["attrs"]["align"]

    assert table_markdown(node) == "| A | B |\n| --- | --- |\n| x | y |"


def test_a_header_row_alone_is_a_table() -> None:
    assert table_markdown(table(1, ["Name"])) == "| Name |\n| --- |"


def test_a_pipe_in_a_cell_is_escaped_so_that_it_stays_in_the_cell() -> None:
    node = table(1, ["a|b"], ["x"])
    _cell_of(node, 1, 0)["content"] = [text("one | two ", CODE), text("\\|")]

    assert table_markdown(node) == "| a\\|b |\n| --- |\n| `one \\| two `\\\\\\| |"


def test_a_cell_is_one_line_and_starts_no_block() -> None:
    node = table(1, ["- item", "# not a heading"], ["1. one", "> quote"])
    _cell_of(node, 1, 1)["content"] = [text("a\nb")]

    assert table_markdown(node) == ("| - item | # not a heading |\n| --- | --- |\n| 1. one | a b |")


def test_the_marks_of_a_cell_are_written_as_in_a_paragraph() -> None:
    node = table(1, ["A"], ["x"])
    _cell_of(node, 1, 0)["content"] = [
        text("bold", BOLD),
        text(" and "),
        text("slanted", ITALIC),
        text(" "),
        text("link", link("https://example.com")),
        text(" ", comment("m-1")),
    ]

    assert table_markdown(node).splitlines()[2] == (
        "| **bold** and _slanted_ [link](https://example.com)&#x20; |"
    )


def test_a_table_stands_between_blocks_with_blank_lines_and_never_carries_its_origin() -> None:
    linked = table(1, ["Name"], ["a"], origin={"sourceId": "s1", "secret": "x"})

    assert document_markdown(doc(paragraph(1, "Before"), linked, paragraph(2, "After"))) == (
        "Before\n\n| Name |\n| --- |\n| a |\n\nAfter\n"
    )


def test_a_list_that_starts_below_one_or_at_no_whole_number_starts_at_one() -> None:
    items = [_item(_p("x"))]

    assert document_markdown(doc(_numbered(0, *items))) == "1. x\n"
    assert document_markdown(doc(_numbered(-4, *items))) == "1. x\n"
    assert document_markdown(doc(_numbered(7.0, *items))) == "7. x\n"  # type: ignore[arg-type]
    assert document_markdown(doc({"type": "orderedList", "content": items})) == "1. x\n"


def test_a_node_the_editor_does_not_have_is_refused() -> None:
    with pytest.raises(ValueError, match="image"):
        document_markdown(doc({"type": "image"}))
