"""Document validation: what the editor makes passes, and nothing else is stored."""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from document_helpers import CASES, block_id, claim, comment, doc, heading, paragraph, text
from groundscribe.document import InvalidDocument, canonical_bytes, empty_document, validate
from groundscribe.document.schema import CHILDREN, MARKS
from groundscribe.document.validation import MAX_DEPTH, MAX_DOCUMENT_BYTES, is_allowed_href

#: What JavaScript's ``\\s`` matches, which the editor refuses in an address.
JAVASCRIPT_WHITESPACE = " \t\x0b\x0c\n\r\u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff" + "".join(
    chr(code) for code in range(0x2000, 0x200B)
)


def _link(href: object) -> dict[str, Any]:
    return {"type": "link", "attrs": {"href": href}}


def _code(*content: dict[str, Any], **attrs: Any) -> dict[str, Any]:
    return {"type": "codeBlock", "attrs": {"id": block_id(90), **attrs}, "content": list(content)}


def _item(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {"type": "listItem", "content": list(blocks)}


def _types(node: dict[str, Any]) -> set[str]:
    return {node["type"]}.union(*(_types(child) for child in node.get("content", ())))


def _mark_types(node: dict[str, Any]) -> set[str]:
    own = {mark["type"] for mark in node.get("marks", ())}
    return own.union(*(_mark_types(child) for child in node.get("content", ())))


@pytest.mark.parametrize("name", sorted(CASES))
def test_every_fixture_document_is_valid(name: str) -> None:
    document = CASES[name]["document"]

    assert validate(document) is document


def test_the_fixtures_cover_every_node_and_mark_type() -> None:
    documents = [case["document"] for case in CASES.values()]

    assert set().union(*map(_types, documents)) == set(CHILDREN)
    assert set().union(*map(_mark_types, documents)) == MARKS


def test_a_new_empty_document_is_valid_and_has_its_own_block_id() -> None:
    first, second = empty_document(), empty_document()

    validate(first)
    assert first["content"][0]["attrs"]["id"] != second["content"][0]["attrs"]["id"]


def test_attributes_with_a_default_may_be_left_out() -> None:
    validate(
        doc(
            {"type": "orderedList", "content": [_item(paragraph(1, "one"))]},
            {"type": "codeBlock", "attrs": {"id": block_id(2)}},
            {"type": "paragraph", "attrs": {"id": block_id(3)}, "content": []},
            paragraph(4, text("plain", {"type": "bold", "attrs": {}})),
        )
    )


def test_several_comments_may_cover_the_same_text() -> None:
    validate(doc(paragraph(1, text("both", claim("c-1"), comment("m-1"), comment("m-2")))))


INVALID: list[tuple[str, object, str, str]] = [
    (
        "not an object",
        ["doc"],
        "contains something that is neither a block nor a piece of text",
        "doc",
    ),
    (
        "the root is not a doc",
        paragraph(1, "text"),
        "has a paragraph in a place where the editor does not allow one",
        "doc",
    ),
    (
        "an empty doc",
        {"type": "doc", "content": []},
        "contains a doc with nothing in it, which cannot be saved",
        "doc",
    ),
    (
        "a doc without content",
        {"type": "doc"},
        "contains a doc with nothing in it, which cannot be saved",
        "doc",
    ),
    (
        "content that is not a list",
        {"type": "doc", "content": {}},
        "contains a doc whose content is malformed",
        "doc",
    ),
    (
        "an unknown node type",
        doc({"type": "table", "content": []}),
        "contains a kind of content the editor does not have, 'table'",
        "doc.content[0]",
    ),
    (
        "a node without a type",
        doc({"content": []}),
        "contains a kind of content the editor does not have, a value of type NoneType",
        "doc.content[0]",
    ),
    (
        "a node type that is not a string",
        doc({"type": 7}),
        "contains a kind of content the editor does not have, a value of type int",
        "doc.content[0]",
    ),
    (
        "an unknown key on a node",
        doc({**paragraph(1, "text"), "style": "color: red"}),
        "contains a paragraph with an unknown setting, 'style'",
        "doc.content[0]",
    ),
    (
        "text at the top level",
        doc(text("loose")),
        "has a text in a place where the editor does not allow one",
        "doc.content[0]",
    ),
    (
        "a hard break in a heading",
        doc({**heading(1, "One line"), "content": [text("One"), {"type": "hardBreak"}]}),
        "has a hardBreak in a place where the editor does not allow one",
        "doc.content[0].content[1]",
    ),
    (
        "a hard break in code",
        doc(_code({"type": "hardBreak"})),
        "has a hardBreak in a place where the editor does not allow one",
        "doc.content[0].content[0]",
    ),
    (
        "a block inside a paragraph",
        doc(paragraph(1, paragraph(2))),
        "has a paragraph in a place where the editor does not allow one",
        "doc.content[0].content[0]",
    ),
    (
        "empty text",
        doc(paragraph(1, text(""))),
        "contains a piece of text that is empty or not text",
        "doc.content[0].content[0]",
    ),
    (
        "text that is not a string",
        doc(paragraph(1, text("x") | {"text": 5})),
        "contains a piece of text that is empty or not text",
        "doc.content[0].content[0]",
    ),
    (
        "text with content",
        doc(paragraph(1, text("x") | {"content": []})),
        "contains a text with an unknown setting, 'content'",
        "doc.content[0].content[0]",
    ),
    (
        "a block without an id",
        doc({"type": "paragraph"}),
        "contains a paragraph without its id",
        "doc.content[0]",
    ),
    (
        "attrs that are not an object",
        doc({"type": "paragraph", "attrs": "p1"}),
        "contains a paragraph whose attributes are malformed",
        "doc.content[0]",
    ),
    (
        "an id of the wrong shape",
        doc({"type": "paragraph", "attrs": {"id": "Not-An-Id!"}}),
        "contains an id that is not ten characters from a-z and 0-9",
        "doc.content[0]",
    ),
    (
        "an id used twice",
        doc(paragraph(1, "one"), paragraph(1, "two")),
        "contains two blocks with the same id, b000000001",
        "doc.content[1]",
    ),
    (
        "an unknown attribute",
        doc({"type": "paragraph", "attrs": {"id": block_id(1), "align": "center"}}),
        "contains a paragraph with an unknown setting, 'align'",
        "doc.content[0]",
    ),
    (
        "a heading without a level",
        doc({**heading(1, "x"), "attrs": {"id": block_id(1)}}),
        "contains a heading without its level",
        "doc.content[0]",
    ),
    (
        "a level-4 heading",
        doc(heading(1, "Too deep", level=4)),
        "contains a heading level other than 1, 2 or 3",
        "doc.content[0]",
    ),
    (
        "a level that is a boolean",
        doc(heading(1, "x", level=True)),
        "contains a heading level other than 1, 2 or 3",
        "doc.content[0]",
    ),
    (
        "a language that is a number",
        doc(_code(language=3)),
        "contains a code language that is neither text nor empty",
        "doc.content[0]",
    ),
    (
        "a list start that is not an integer",
        doc({"type": "orderedList", "attrs": {"start": "3"}, "content": [_item(paragraph(1))]}),
        "contains a list start that is not a whole number",
        "doc.content[0]",
    ),
    (
        "an empty list",
        doc({"type": "bulletList", "content": []}),
        "contains a bulletList with nothing in it, which cannot be saved",
        "doc.content[0]",
    ),
    (
        "a list holding a paragraph",
        doc({"type": "bulletList", "content": [paragraph(1)]}),
        "has a paragraph in a place where the editor does not allow one",
        "doc.content[0].content[0]",
    ),
    (
        "a list item that starts with a list",
        doc({"type": "bulletList", "content": [_item({"type": "horizontalRule"})]}),
        "contains a list item that does not start with a paragraph",
        "doc.content[0].content[0]",
    ),
    (
        "an empty quotation",
        doc({"type": "blockquote"}),
        "contains a blockquote with nothing in it, which cannot be saved",
        "doc.content[0]",
    ),
    (
        "a rule with content",
        doc({"type": "horizontalRule", "content": []}),
        "contains a horizontalRule with an unknown setting, 'content'",
        "doc.content[0]",
    ),
    (
        "marks that are not a list",
        doc(paragraph(1, text("x") | {"marks": "bold"})),
        "contains text whose formatting is malformed",
        "doc.content[0].content[0]",
    ),
    (
        "a mark that is not an object",
        doc(paragraph(1, text("x") | {"marks": ["bold"]})),
        "contains text whose formatting is malformed",
        "doc.content[0].content[0]",
    ),
    (
        "an unknown mark type",
        doc(paragraph(1, text("x", {"type": "underline"}))),
        "contains a kind of formatting the editor does not have, 'underline'",
        "doc.content[0].content[0]",
    ),
    (
        "an unknown key on a mark",
        doc(paragraph(1, text("x", {"type": "bold", "class": "big"}))),
        "contains bold formatting with an unknown setting, 'class'",
        "doc.content[0].content[0]",
    ),
    (
        "attrs on a mark that takes none",
        doc(paragraph(1, text("x", {"type": "bold", "attrs": {"weight": 700}}))),
        "contains bold formatting with settings it does not take",
        "doc.content[0].content[0]",
    ),
    (
        "formatting inside code",
        doc(_code(text("x", {"type": "bold"}))),
        "has bold formatting in a place where the editor does not allow it",
        "doc.content[0].content[0]",
    ),
    (
        "a mark repeated",
        doc(paragraph(1, text("x", {"type": "bold"}, {"type": "bold"}))),
        "contains text with bold formatting applied twice",
        "doc.content[0].content[0]",
    ),
    (
        "two claims on the same text",
        doc(paragraph(1, text("x", claim("c-1"), claim("c-2")))),
        "contains text with claim formatting applied twice",
        "doc.content[0].content[0]",
    ),
    (
        "the same comment twice",
        doc(paragraph(1, text("x", comment("m-1"), comment("m-1")))),
        "contains text with comment formatting applied twice",
        "doc.content[0].content[0]",
    ),
    (
        "a claim without an id",
        doc(paragraph(1, text("x", {"type": "claim"}))),
        "contains claim formatting that needs exactly one setting, claimId",
        "doc.content[0].content[0]",
    ),
    (
        "a claim with an extra attribute",
        doc(paragraph(1, text("x", {"type": "claim", "attrs": {"claimId": "c", "state": "ok"}}))),
        "contains claim formatting that needs exactly one setting, claimId",
        "doc.content[0].content[0]",
    ),
    (
        "an empty comment id",
        doc(paragraph(1, text("x", comment("")))),
        "contains comment formatting with an empty or malformed commentId",
        "doc.content[0].content[0]",
    ),
    (
        "a link that is not a string",
        doc(paragraph(1, text("x", _link(None)))),
        "contains link formatting with an empty or malformed href",
        "doc.content[0].content[0]",
    ),
    (
        "a script link",
        doc(paragraph(1, text("x", _link("javascript:alert(1)")))),
        "contains a link that cannot be saved: an address must start with http://, "
        "https:// or mailto: and have no spaces or control characters",
        "doc.content[0].content[0]",
    ),
]


@pytest.mark.parametrize(
    ("document", "sentence", "path"),
    [case[1:] for case in INVALID],
    ids=[case[0] for case in INVALID],
)
def test_a_document_the_editor_could_not_have_made_is_refused(
    document: object, sentence: str, path: str
) -> None:
    with pytest.raises(InvalidDocument) as refused:
        validate(document)

    assert str(refused.value) == f"The article {sentence} ({path})."


@pytest.mark.parametrize(
    "href",
    [
        "https://example.com/a?b=c#d",
        "http://localhost:8000",
        "HTTPS://EXAMPLE.COM",
        "mailto:writer@example.com",
    ],
)
def test_links_to_the_web_and_to_mail_are_allowed(href: str) -> None:
    assert is_allowed_href(href)
    validate(doc(paragraph(1, text("link", _link(href)))))


@pytest.mark.parametrize(
    "href",
    [
        "javascript:alert(1)",
        "data:text/html,hello",
        "file:///etc/hosts",
        "ftp://example.com",
        "//example.com",
        "example.com",
        " https://example.com",
        "https://example.com/a b",
        "https://example.com/\u0000",
        f"https://example.com/{chr(0xA0)}",
        f"https://example.com/{chr(0xFEFF)}",
        "",
        *(f"https://example.com/{character}" for character in JAVASCRIPT_WHITESPACE),
        *(f"https://example.com/{chr(code)}" for code in (*range(0x20), *range(0x7F, 0xA0))),
    ],
)
def test_any_other_address_is_not_a_link(href: str) -> None:
    assert not is_allowed_href(href)


def test_the_message_never_repeats_the_text_of_the_document() -> None:
    private = "the sentence nobody else may read"
    document = doc(paragraph(1, private), {"type": "table", "caption": private})

    with pytest.raises(InvalidDocument) as refused:
        validate(document)

    assert private not in str(refused.value)


def test_a_long_made_up_type_name_is_cut_short_in_the_message() -> None:
    with pytest.raises(InvalidDocument) as refused:
        validate(doc({"type": "x" * 5000}))

    assert len(str(refused.value)) < 160


def test_a_document_at_the_size_limit_is_accepted_and_one_over_is_refused() -> None:
    def sized(filler: int) -> dict[str, Any]:
        return doc(paragraph(1, "x" * filler))

    largest = MAX_DOCUMENT_BYTES - (len(canonical_bytes(sized(1))) - 1)

    validate(sized(largest))
    with pytest.raises(InvalidDocument, match="too large"):
        validate(sized(largest + 1))


def test_the_size_limit_counts_bytes_not_characters() -> None:
    with pytest.raises(InvalidDocument, match="too large"):
        validate(doc(paragraph(1, "é" * (MAX_DOCUMENT_BYTES // 2))))


def _nested(levels: int) -> dict[str, Any]:
    node = paragraph(1, "deep")
    for _ in range(levels):
        node = {"type": "blockquote", "content": [node]}
    return doc(node)


def test_nesting_is_allowed_up_to_the_limit_and_refused_beyond_it() -> None:
    """The text of a paragraph inside ``n`` quotations is ``n + 2`` levels below the root."""
    validate(_nested(MAX_DEPTH - 2))
    with pytest.raises(InvalidDocument, match=f"nested more than {MAX_DEPTH} levels") as refused:
        validate(_nested(MAX_DEPTH - 1))
    assert len(str(refused.value)) < 120


def test_half_a_surrogate_pair_is_refused_rather_than_stored_broken() -> None:
    with pytest.raises(InvalidDocument, match="surrogate"):
        validate(doc(paragraph(1, "broken \ud83d emoji")))


def test_validation_does_not_change_the_document() -> None:
    document = CASES["every-node-and-mark"]["document"]
    before = copy.deepcopy(document)

    validate(document)

    assert document == before


def test_an_address_is_refused_for_characters_python_and_javascript_disagree_on() -> None:
    """U+0085 is whitespace to Python's ``\\s`` only, and a control character to both."""
    assert not is_allowed_href("https://example.com/\u0085")
    assert not is_allowed_href("https://example.com/\u009f")
    assert is_allowed_href("https://example.com/\u00a1\u180e\u200b")


def test_an_address_may_start_with_the_scheme_in_any_case() -> None:
    assert is_allowed_href("MailTo:writer@example.com")
    assert not is_allowed_href("xhttps://example.com")


def _refusal_of(document: object) -> str:
    with pytest.raises(InvalidDocument) as refused:
        validate(document)
    return str(refused.value)


@pytest.mark.parametrize(
    "document",
    [case[1] for case in INVALID]
    + [
        doc(paragraph(1, "x" * (MAX_DOCUMENT_BYTES + 1))),
        doc(paragraph(1, "broken \ud83d emoji")),
        _nested(MAX_DEPTH),
    ],
)
def test_every_refusal_is_a_sentence_for_a_writer_ending_in_the_path(document: object) -> None:
    assert re.fullmatch(r"The article [^()]*\(doc[\w.\[\]]*\)\.", _refusal_of(document))
