"""Asking the model for the edit, in the shape the passage allows.

The answer is held to a schema. For a passage inside one block the replacement
must be the content of one paragraph; an answer that is not is sent back through
the generator's repair ladder like any other answer that does not fit its
schema, and fails the group if the ladder is spent.
"""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from groundscribe.connections.targets import PreparedModel
from groundscribe.document.markdown import is_inline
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
                "quotation, code fence, rule or blank line"
            )
        return replacement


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
    schema = RangeEdit if material.kind == "range" else BlocksEdit
    result = await model.generator.generate(
        operation,
        model.target,
        template_id=PROPOSE_EDITS_TEMPLATE,
        variables=material.variables(),
        schema=schema,
    )
    return result.value


__all__ = [
    "PROPOSE_EDITS_TEMPLATE",
    "UNUSABLE_ANSWERS",
    "BlocksEdit",
    "Elsewhere",
    "RangeEdit",
    "propose",
]
