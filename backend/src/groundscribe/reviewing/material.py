"""What the model is given besides the rules: the article, the rounds before and the writer's line.
No model is asked.

The article is sent whole, as Markdown, or the review is not made: an editor who read half of
an article cannot say whether it is ready. Of the rounds before, the editor is told what it found
and what the writer did about it (:mod:`groundscribe.reviewing.rounds`). Nothing else of the
article is sent: not the sources, and not what the claim check found, since whether the facts
hold is the claim check's business and the editor reads the writing.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.document.markdown import document_markdown
from groundscribe.reviewing.errors import NO_TEXT, TOO_LONG, ReviewStopped
from groundscribe.reviewing.limits import MAX_ARTICLE_CHARS
from groundscribe.reviewing.rounds import EarlierRound
from groundscribe.reviewing.snapshot import Snapshot


@dataclass(frozen=True)
class Material:
    """Everything a review is written from."""

    #: The article at the revision the snapshot read, as Markdown.
    article: str
    #: The rounds before this one, the oldest first.
    earlier: tuple[EarlierRound, ...]
    #: The writer's line for the editor, if any.
    brief: str | None


def prepare(snapshot: Snapshot, brief: str | None) -> Material:
    """The material for the snapshot, and the writer's ``brief``.

    Raises :class:`~groundscribe.reviewing.errors.ReviewStopped` when the article has no text
    now, or is too long to be read in one go.
    """
    article = document_markdown(snapshot.document)
    if not article.strip():
        raise ReviewStopped.because(NO_TEXT)
    if len(article) > MAX_ARTICLE_CHARS:
        raise ReviewStopped.because(TOO_LONG)
    return Material(article=article, earlier=snapshot.earlier, brief=brief)


__all__ = ["Material", "prepare"]
