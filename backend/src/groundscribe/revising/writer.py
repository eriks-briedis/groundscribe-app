"""Asking the model for the revised article, and telling the article from what it says about it.

The model answers with the whole article, then a line holding only ``===NOTE===``, then
a sentence or two on what it did. The article part is streamed to the writer as it
arrives; the note is not, because it is the model's comment on a text the writer has not
seen yet. A model that leaves the line out has no note, and the whole answer is the
article. Models still sometimes wrap the article in a code fence, and that habit is undone
here; nothing else about the answer is touched, because a paragraph the model left as it
was must stay as it was.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from groundscribe.connections.targets import PreparedModel
from groundscribe.editing.limits import MAX_NOTE_CHARS
from groundscribe.llm.generation import strip_code_fence
from groundscribe.prompts.delimiters import attribute, defuse, restore
from groundscribe.provenance import models
from groundscribe.revising.limits import output_tokens
from groundscribe.revising.material import Material

REVISE_ARTICLE_TEMPLATE = "revise_article"

#: The line that ends the article and starts the model's note.
NOTE_MARKER = "===NOTE==="

#: The tags the prompt fences the writer's text in.
QUOTED_TAGS = ("notes", "article", "source")

_MARKER_LINE = re.compile(rf"^[ \t]*{NOTE_MARKER}[ \t]*$", re.MULTILINE)
_FENCES = ("```", "~~~")


@dataclass(frozen=True)
class Answer:
    """What the model said, told apart."""

    #: The revised article as Markdown; empty if the model sent none.
    markdown: str
    #: What the model says it did; ``None`` when it said nothing.
    note: str | None


def prompt_variables(material: Material) -> dict[str, Any]:
    """What the prompt is written from: the notes, the article and the sources, nothing else."""
    return {
        "notes": [defuse(note, *QUOTED_TAGS) for note in material.notes],
        "article": defuse(material.article, *QUOTED_TAGS).strip("\n"),
        "sources": [
            {"name": attribute(item.name), "text": defuse(item.text, *QUOTED_TAGS)}
            for item in material.sources.sources
        ],
        "cut": material.sources.cut,
    }


class ArticleStream:
    """Passes on the article part of an answer as it arrives, and nothing after it.

    Text goes on a line at a time, except for the line being written, which is held back
    for as long as it could still turn out to be the line that ends the article.
    """

    def __init__(self, emit: Callable[[str], None]) -> None:
        self._emit = emit
        self._line = ""
        self._ended = False

    def add(self, piece: str) -> None:
        if self._ended:
            return
        *lines, self._line = (self._line + piece).split("\n")
        for line in lines:
            if line.strip() == NOTE_MARKER:
                self._end()
                return
            self._emit(f"{line}\n")
        if self._line and not NOTE_MARKER.startswith(self._line.strip()):
            self._emit(self._line)
            self._line = ""

    def finish(self) -> None:
        """The answer is complete: what was held back is the article's, unless it is the marker."""
        if not self._ended and self._line and self._line.strip() != NOTE_MARKER:
            self._emit(self._line)
        self._end()

    def _end(self) -> None:
        self._ended = True
        self._line = ""


async def write_revision(
    prepared: PreparedModel,
    operation: models.Operation,
    material: Material,
    *,
    on_text: Callable[[str], None],
    cancelled: Callable[[], bool],
) -> Answer:
    """The model's revision of the article, with the article part of its text passed to
    ``on_text`` as it arrives.

    The output budget is the article's, whatever the connection's own. Raises
    :class:`~groundscribe.llm.generation.GenerationFailed`, and
    :class:`~groundscribe.llm.generation.GenerationCancelled` when ``cancelled`` says so.
    """
    stream = ArticleStream(on_text)
    text = await prepared.stream_text(
        operation,
        template_id=REVISE_ARTICLE_TEMPLATE,
        variables=prompt_variables(material),
        max_output_tokens=output_tokens(material.article),
        on_text=stream.add,
        cancelled=cancelled,
    )
    stream.finish()
    return split_answer(text, material.article)


def split_answer(raw: str, article: str) -> Answer:
    """The article and the note in the model's ``raw`` answer, as they are to be kept.

    The article is what comes before the first line holding only the marker. Whatever
    comes after it is the note, a second marker line taken out of it. A code fence around
    the article is removed, unless ``article``, the text that was sent, is itself fenced.
    The tags the prompt defused are put back, in case the model copied them.
    """
    text = _unfenced(raw.replace("\r\n", "\n"), article)
    first, *rest = _MARKER_LINE.split(text)
    markdown = restore(_unfenced(first, article), *QUOTED_TAGS).strip()
    note = " ".join(" ".join(restore(part, *QUOTED_TAGS).split()) for part in rest if part.strip())
    return Answer(markdown, note[:MAX_NOTE_CHARS] or None)


def _unfenced(text: str, article: str) -> str:
    if article.lstrip().startswith(_FENCES):
        return text.strip()
    return strip_code_fence(text)


__all__ = [
    "NOTE_MARKER",
    "QUOTED_TAGS",
    "REVISE_ARTICLE_TEMPLATE",
    "Answer",
    "ArticleStream",
    "prompt_variables",
    "split_answer",
    "write_revision",
]
