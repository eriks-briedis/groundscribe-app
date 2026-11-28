"""Document validation: what the editor makes passes, and nothing else is stored."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from document_helpers import CASES, block_id, claim, comment, doc, heading, paragraph, text
from groundscribe.document import InvalidDocument, canonical_bytes, empty_document, validate
from groundscribe.document.schema import CHILDREN, MARKS
from groundscribe.document.validation import MAX_DEPTH, MAX_DOCUMENT_BYTES, is_allowed_href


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


INVALID: list[tuple[str, object, str]] = [
    ("not an object", ["doc"], "doc: a node must be an object"),
    ("the root is not a doc", paragraph(1, "text"), "doc: a paragraph is not allowed here"),
    ("an empty doc", {"type": "doc", "content": []}, "doc: a doc cannot be empty"),
    ("a doc without content", {"type": "doc"}, "doc: a doc cannot be empty"),
    ("content that is not a list", {"type": "doc", "content": {}}, "content must be a list"),
    (
        "an unknown node type",
        doc({"type": "table", "content": []}),
        r"doc\.content\[0\]: unknown node type 'table'",
    ),
    ("a node without a type", doc({"content": []}), "unknown node type of type NoneType"),
    ("a node type that is not a string", doc({"type": 7}), "unknown node type of type int"),
    (
        "an unknown key on a node",
        doc({**paragraph(1, "text"), "style": "color: red"}),
        "a paragraph has no 'style'",
    ),
    ("text at the top level", doc(text("loose")), "a text is not allowed here"),
    (
        "a hard break in a heading",
        doc({**heading(1, "One line"), "content": [text("One"), {"type": "hardBreak"}]}),
        r"content\[1\]: a hardBreak is not allowed here",
    ),
    ("a hard break in code", doc(_code({"type": "hardBreak"})), "a hardBreak is not allowed here"),
    ("a block inside a paragraph", doc(paragraph(1, paragraph(2))), "a paragraph is not allowed"),
    ("empty text", doc(paragraph(1, text(""))), "text must be a string that is not empty"),
    (
        "text that is not a string",
        doc(paragraph(1, text("x") | {"text": 5})),
        "text must be a string",
    ),
    (
        "text with content",
        doc(paragraph(1, text("x") | {"content": []})),
        "a text has no 'content'",
    ),
    ("a block without an id", doc({"type": "paragraph"}), "a paragraph needs the attribute id"),
    (
        "attrs that are not an object",
        doc({"type": "paragraph", "attrs": "p1"}),
        "attrs must be an object",
    ),
    (
        "an id of the wrong shape",
        doc({"type": "paragraph", "attrs": {"id": "Not-An-Id!"}}),
        "id must be ten characters from a-z and 0-9",
    ),
    (
        "an id used twice",
        doc(paragraph(1, "one"), paragraph(1, "two")),
        r"doc\.content\[1\]: the id b000000001 is used by an earlier block",
    ),
    (
        "an unknown attribute",
        doc({"type": "paragraph", "attrs": {"id": block_id(1), "align": "center"}}),
        "the attrs of a paragraph has no 'align'",
    ),
    ("a heading without a level", doc({**heading(1, "x"), "attrs": {"id": block_id(1)}}), "level"),
    ("a level-4 heading", doc(heading(1, "Too deep", level=4)), "level must be 1, 2 or 3"),
    ("a level that is a boolean", doc(heading(1, "x", level=True)), "level must be 1, 2 or 3"),
    ("a language that is a number", doc(_code(language=3)), "language must be a string or null"),
    (
        "a list start that is not an integer",
        doc({"type": "orderedList", "attrs": {"start": "3"}, "content": [_item(paragraph(1))]}),
        "start must be an integer",
    ),
    ("an empty list", doc({"type": "bulletList", "content": []}), "a bulletList cannot be empty"),
    (
        "a list holding a paragraph",
        doc({"type": "bulletList", "content": [paragraph(1)]}),
        "a paragraph is not allowed here",
    ),
    (
        "a list item that starts with a list",
        doc({"type": "bulletList", "content": [_item({"type": "horizontalRule"})]}),
        "a listItem must start with a paragraph",
    ),
    ("an empty quotation", doc({"type": "blockquote"}), "a blockquote cannot be empty"),
    (
        "a rule with content",
        doc({"type": "horizontalRule", "content": []}),
        "a horizontalRule has no 'content'",
    ),
    (
        "marks that are not a list",
        doc(paragraph(1, text("x") | {"marks": "bold"})),
        "marks must be",
    ),
    ("a mark that is not an object", doc(paragraph(1, text("x") | {"marks": ["bold"]})), "a mark"),
    (
        "an unknown mark type",
        doc(paragraph(1, text("x", {"type": "underline"}))),
        "unknown mark type 'underline'",
    ),
    (
        "an unknown key on a mark",
        doc(paragraph(1, text("x", {"type": "bold", "class": "big"}))),
        "the mark bold has no 'class'",
    ),
    (
        "attrs on a mark that takes none",
        doc(paragraph(1, text("x", {"type": "bold", "attrs": {"weight": 700}}))),
        "the mark bold takes no attrs",
    ),
    (
        "formatting inside code",
        doc(_code(text("x", {"type": "bold"}))),
        "the mark bold is not allowed here",
    ),
    (
        "a mark repeated",
        doc(paragraph(1, text("x", {"type": "bold"}, {"type": "bold"}))),
        "repeated",
    ),
    (
        "two claims on the same text",
        doc(paragraph(1, text("x", claim("c-1"), claim("c-2")))),
        "the mark claim is repeated",
    ),
    (
        "the same comment twice",
        doc(paragraph(1, text("x", comment("m-1"), comment("m-1")))),
        "the mark comment is repeated",
    ),
    ("a claim without an id", doc(paragraph(1, text("x", {"type": "claim"}))), "claimId"),
    (
        "a claim with an extra attribute",
        doc(paragraph(1, text("x", {"type": "claim", "attrs": {"claimId": "c", "state": "ok"}}))),
        "the mark claim needs exactly the attribute claimId",
    ),
    (
        "an empty comment id",
        doc(paragraph(1, text("x", comment("")))),
        "commentId must be a string",
    ),
    ("a link that is not a string", doc(paragraph(1, text("x", _link(None)))), "href must be"),
    (
        "a script link",
        doc(paragraph(1, text("x", _link("javascript:alert(1)")))),
        "a link must be an http, https or mailto address",
    ),
]


@pytest.mark.parametrize(
    ("document", "message"), [case[1:] for case in INVALID], ids=[case[0] for case in INVALID]
)
def test_a_document_the_editor_could_not_have_made_is_refused(
    document: object, message: str
) -> None:
    with pytest.raises(InvalidDocument, match=message):
        validate(document)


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

    assert len(str(refused.value)) < 120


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
