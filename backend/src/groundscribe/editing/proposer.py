"""Asking the model for the edit, in the shape the passage allows.

The answer is held to a schema that depends on the passage. For text inside one
block the replacement must be the content of one paragraph; for text inside a
code block it is raw text; for blocks that are not adjacent siblings it must have
one block for each. An answer that does not fit is sent back through the
generator's repair ladder like any other, and fails the group if the ladder is
spent.
"""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from groundscribe.connections.targets import PreparedModel
from groundscribe.document.markdown import is_inline, split_blocks
from groundscribe.editing.errors import CUT_OFF_ANSWER, DECLINED, UNUSABLE_ANSWER
from groundscribe.editing.limits import (
    MAX_NOTE_CHARS,
    MAX_REASON_CHARS,
    MAX_REPLACEMENT_CHARS,
    MAX_SUGGESTION_QUOTE_CHARS,
)
from groundscribe.editing.material import Material
from groundscribe.provenance import models

PROPOSE_EDITS_TEMPLATE = "propose_edits"


class Elsewhere(BaseModel):
    """A change the answer says is needed in the article outside the passage."""

    #: Words copied exactly from one block of the article.
    quote: str = Field(min_length=1, max_length=MAX_SUGGESTION_QUOTE_CHARS)
    replacement: str = Field(max_length=MAX_REPLACEMENT_CHARS)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_REASON_CHARS)]


class BlocksEdit(BaseModel):
    """The answer for a passage of whole blocks: the replacement is block Markdown."""

    replacement: str = Field(max_length=MAX_REPLACEMENT_CHARS)
    #: What was done, or what could not be because the sources do not say it.
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_CHARS)] | None
    elsewhere: list[Elsewhere]


class RangeEdit(BlocksEdit):
    """The answer for a passage inside one block: the replacement is inline Markdown."""

    @field_validator("replacement")
    @classmethod
    def _inline(cls, replacement: str) -> str:
        if not is_inline(replacement):
            raise ValueError(
                "the replacement must be the content of one paragraph: no heading, list, "
                "quotation, code fence, rule, indented first line or blank line"
            )
        return replacement


class CodeEdit(BlocksEdit):
    """The answer for a passage inside a code block: the replacement is raw text, whatever it
    holds, and is inserted as it is."""


_HEADING_MARKER = re.compile(r"#{1,6}[ \t]+")
_FENCE_START = re.compile(r"(?:`{3,}|~{3,})")


def _is_one_text_block(block: str) -> bool:
    """Whether the Markdown block is what a paragraph, a heading or a code block is written as."""
    if _FENCE_START.match(block):
        return True
    return is_inline(_HEADING_MARKER.sub("", block, count=1))


def in_place_edit(count: int) -> type[BlocksEdit]:
    """The answer for ``count`` blocks that are not adjacent siblings (list items, a paragraph
    and a list): the replacement has one block for each, in the same order, because each
    is replaced where it stands."""

    class InPlaceEdit(BlocksEdit):
        @field_validator("replacement")
        @classmethod
        def _one_for_each(cls, replacement: str) -> str:
            blocks = split_blocks(replacement)
            if len(blocks) != count:
                raise ValueError(
                    f"the replacement must have exactly {count} blocks, one for each block of "
                    f"the passage in the same order, separated by blank lines; it has {len(blocks)}"
                )
            if not all(_is_one_text_block(block) for block in blocks):
                raise ValueError(
                    "each block of the replacement must be a paragraph, a heading or a code "
                    "fence: no list, quotation or rule"
                )
            return replacement

    return InPlaceEdit


def schema_for(material: Material) -> type[BlocksEdit]:
    """The schema the answer for the passage is held to."""
    if material.kind == "range":
        return RangeEdit
    if material.kind == "code":
        return CodeEdit
    return in_place_edit(material.block_count) if material.in_place else BlocksEdit


#: How a failed call ends for the group, by what the generator says went wrong with the answer.
#: Any other failure is the endpoint's, and stops the run.
UNUSABLE_ANSWERS: dict[str, str] = {
    "invalid_json": UNUSABLE_ANSWER,
    "invalid_schema": UNUSABLE_ANSWER,
    "truncated": CUT_OFF_ANSWER,
    "refused": DECLINED,
}


async def propose(
    model: PreparedModel, operation: models.Operation, material: Material
) -> BlocksEdit:
    """The model's answer for the passage, valid for its schema.

    Raises :class:`~groundscribe.llm.generation.GenerationFailed`; its
    ``error_type`` is a key of :data:`UNUSABLE_ANSWERS` when the model answered
    but the answer cannot be used, and anything else when the endpoint failed.
    """
    result = await model.generator.generate(
        operation,
        model.target,
        template_id=PROPOSE_EDITS_TEMPLATE,
        variables=material.variables(),
        schema=schema_for(material),
    )
    return result.value


__all__ = [
    "PROPOSE_EDITS_TEMPLATE",
    "UNUSABLE_ANSWERS",
    "BlocksEdit",
    "CodeEdit",
    "Elsewhere",
    "RangeEdit",
    "in_place_edit",
    "propose",
    "schema_for",
]
