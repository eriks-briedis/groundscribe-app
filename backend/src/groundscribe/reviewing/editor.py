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
from groundscribe.reviewing.schemas import EditorReview

REVIEW_ARTICLE_TEMPLATE = "review_article"

#: The tags the prompt fences the writer's text in.
QUOTED_TAGS = ("article", "claims", "brief")


def prompt_variables(material: Material) -> dict[str, Any]:
    """What the prompt is written from: the article, the claims and the writer's line."""
    return {
        "article": defuse(material.article, *QUOTED_TAGS).strip("\n"),
        "claims": [
            {"text": defuse(claim.text, *QUOTED_TAGS), "state": claim.state.value}
            for claim in material.claims
        ],
        "claims_left_out": material.claims_left_out,
        "brief": None if material.brief is None else defuse(material.brief, *QUOTED_TAGS),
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
        schema=EditorReview,
    )
    return result.value


__all__ = ["QUOTED_TAGS", "REVIEW_ARTICLE_TEMPLATE", "ask_editor", "prompt_variables"]
