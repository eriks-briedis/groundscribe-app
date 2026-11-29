"""Checking what the model answered against the article it was asked about, and not believing it.

The model returns an article and a note. The code decides what is kept: an answer with no
article is no answer; an article that says what the article already says, whatever the
spacing inside its lines, is no revision; and every figure of the revision that neither
the article, the notes nor the sources shown state is listed for the writer to look at,
read as the writer will read it. Nothing is repaired or guessed.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.editing.verify import unstated_figures
from groundscribe.revising.errors import UNUSABLE_ANSWER, RevisionStopped, no_change
from groundscribe.revising.material import Material
from groundscribe.revising.writer import Answer


@dataclass(frozen=True)
class Revision:
    """The revision of the article that is kept for the writer to decide on."""

    markdown: str
    note: str | None
    #: Figures of the revision that the article, the notes and the sources shown do not state.
    unverified_figures: tuple[str, ...]


def verify(answer: Answer, material: Material) -> Revision:
    """The revision in ``answer``, if it is one.

    Raises :class:`~groundscribe.revising.errors.RevisionStopped`, with the sentence for the
    writer, when the answer has no article or changes nothing.
    """
    if not answer.markdown:
        raise RevisionStopped.because(UNUSABLE_ANSWER)
    if _lines(answer.markdown) == _lines(material.article):
        raise RevisionStopped(no_change(answer.note))
    known = [material.article, *material.notes, *(item.text for item in material.sources.sources)]
    return Revision(
        markdown=answer.markdown,
        note=answer.note,
        unverified_figures=tuple(unstated_figures(answer.markdown, known)),
    )


def _lines(markdown: str) -> list[str]:
    """The lines of the Markdown with the whitespace inside each of them as one space, runs of
    blank lines as one, and none at either end."""
    lines: list[str] = []
    for line in (" ".join(each.split()) for each in markdown.split("\n")):
        if line or (lines and lines[-1]):
            lines.append(line)
    while lines and not lines[-1]:
        lines.pop()
    return lines


__all__ = ["Revision", "verify"]
