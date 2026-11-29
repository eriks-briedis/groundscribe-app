"""Asking the model for the article, and tidying what it answers.

The model is told to answer with the article alone. Models still sometimes
wrap it in a code fence or open with a line of introduction, and those two
habits are undone here; nothing else about the answer is touched.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from groundscribe.connections.targets import PreparedModel
from groundscribe.drafting.brief import Brief
from groundscribe.drafting.material import Material
from groundscribe.llm.generation import strip_code_fence
from groundscribe.prompts.delimiters import attribute, defuse, restore
from groundscribe.provenance import models

DRAFT_ARTICLE_TEMPLATE = "draft_article"

#: The tags the prompt fences the writer's quoted sources and samples in.
QUOTED_TAGS = ("source", "writing_sample")

#: Introductions are at most this many lines.
_MAX_PREFACE_LINES = 2

#: Three or more line breaks in a row, blank lines holding spaces included.
_BLANK_RUNS = re.compile(r"\n(?:[ \t]*\n){2,}")


def prompt_variables(brief: Brief, material: Material) -> dict[str, Any]:
    """What the prompt is written from: the brief and the material, nothing else."""
    return {
        "pointers": brief.pointers,
        "notes": brief.notes,
        "reader": brief.reader,
        "voice": brief.voice,
        "words": brief.length.words,
        "min_words": brief.length.min_words,
        "sources": [
            {"name": attribute(item.name), "text": defuse(item.text, "source", "writing_sample")}
            for item in material.sources
        ],
        "cut": material.cut,
        "sample": None
        if material.sample is None
        else defuse(material.sample, "writing_sample", "source"),
    }


async def write_draft(
    prepared: PreparedModel,
    operation: models.Operation,
    brief: Brief,
    material: Material,
    *,
    on_text: Callable[[str], None],
    cancelled: Callable[[], bool],
) -> str:
    """The article the model writes, as Markdown, with its text passed to ``on_text`` as it arrives.

    The output budget is the brief's length's, whatever the connection's own.
    Raises :class:`~groundscribe.llm.generation.GenerationFailed`, and
    :class:`~groundscribe.llm.generation.GenerationCancelled` when ``cancelled``
    says so.
    """
    result = await prepared.generator.generate_text(
        operation,
        replace(prepared.target, max_output_tokens=brief.length.output_tokens),
        template_id=DRAFT_ARTICLE_TEMPLATE,
        variables=prompt_variables(brief, material),
        on_text=on_text,
        cancelled=cancelled,
    )
    return clean_draft(result.text)


def clean_draft(raw: str) -> str:
    """The answer without a code fence around all of it, without a line of
    introduction before the title, and without runs of blank lines. The tags the
    prompt defused in what it quoted are put back, in case the model copied them."""
    text = _without_introduction(strip_code_fence(raw).replace("\r\n", "\n"))
    text = restore(text, *QUOTED_TAGS)
    return _BLANK_RUNS.sub("\n\n", text).strip()


def _without_introduction(text: str) -> str:
    """``text`` from its first ``# `` heading when what comes before is an introduction.

    That is one or two lines, the last ending with a colon ("Here is the
    article:"). Anything longer is the writer's text and stays.
    """
    lines = text.split("\n")
    title = next((number for number, line in enumerate(lines) if line.startswith("# ")), None)
    if title is None:
        return text
    before = [line.strip() for line in lines[:title] if line.strip()]
    if 1 <= len(before) <= _MAX_PREFACE_LINES and before[-1].endswith(":"):
        return "\n".join(lines[title:])
    return text


__all__ = [
    "DRAFT_ARTICLE_TEMPLATE",
    "clean_draft",
    "prompt_variables",
    "write_draft",
]
