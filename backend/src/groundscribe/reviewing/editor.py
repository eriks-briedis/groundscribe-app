"""Asking the model for the review, with everything it is given fenced as the writer's text.

The call is structured and goes through the generator that every job uses, so the answer is
validated, repaired once or twice when it does not fit, and recorded.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from groundscribe.connections.targets import PreparedModel
from groundscribe.prompts.delimiters import defuse
from groundscribe.provenance import models
from groundscribe.reviewing.limits import OUTPUT_TOKENS
from groundscribe.reviewing.material import Material
from groundscribe.reviewing.repeats import schema_for
from groundscribe.reviewing.rounds import EarlierNote, EarlierRound, decided_against, told
from groundscribe.reviewing.schemas import EditorReview

REVIEW_ARTICLE_TEMPLATE = "review_article"

#: The tags the prompt fences the writer's text in.
QUOTED_TAGS = ("article", "earlier_rounds", "brief")


def prompt_variables(material: Material) -> dict[str, Any]:
    """What the prompt is written from: the article, the rounds before it and the writer's line.

    What an earlier round said is the editor's own words and the writer's article, quoted, so it
    is fenced and defused like the article is.
    """
    return {
        "article": defuse(material.article, *QUOTED_TAGS).strip("\n"),
        "earlier_rounds": [_round(told) for told in material.earlier],
        "brief": None if material.brief is None else defuse(material.brief, *QUOTED_TAGS),
    }


def _round(told: EarlierRound) -> dict[str, Any]:
    return {
        "round": told.round,
        "verdict": told.verdict.value,
        "notes": [_note(note) for note in told.notes],
    }


def _note(note: EarlierNote) -> dict[str, str]:
    quote, body = told(note)
    return {
        "kind": note.kind.value,
        "weight": note.weight.value,
        "outcome": note.outcome,
        "quote": defuse(quote, *QUOTED_TAGS),
        "body": defuse(body, *QUOTED_TAGS),
    }


async def ask_editor(
    prepared: PreparedModel, operation: models.Operation, material: Material
) -> EditorReview:
    """The model's review of the article.

    The output budget is the review's, whatever the connection's own. Raises
    :class:`~groundscribe.llm.generation.GenerationFailed`.
    """
    result = await prepared.generator.generate(
        operation,
        replace(prepared.target, max_output_tokens=OUTPUT_TOKENS),
        template_id=REVIEW_ARTICLE_TEMPLATE,
        variables=prompt_variables(material),
        schema=schema_for(decided_against(material.earlier)),
    )
    return result.value


__all__ = ["QUOTED_TAGS", "REVIEW_ARTICLE_TEMPLATE", "ask_editor", "prompt_variables"]
