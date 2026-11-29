"""What the model is given besides the rules: the notes, the article and the sources. No model
is asked.

The article is sent whole, as Markdown, or the revision is not made: a model asked to
rewrite part of an article cannot be trusted to leave the rest alone. The sources are
chosen by the rule a draft is shown its sources by.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.document.markdown import document_markdown
from groundscribe.revising.errors import TOO_LONG, RevisionStopped
from groundscribe.revising.limits import MAX_ARTICLE_CHARS
from groundscribe.revising.snapshot import Snapshot
from groundscribe.sources.selection import SourceSelection, choose_sources


@dataclass(frozen=True)
class Material:
    """Everything a revision is written from."""

    #: The words of the notes, oldest first.
    notes: tuple[str, ...]
    #: The article at the revision the snapshot read, as Markdown.
    article: str
    sources: SourceSelection


def prepare(snapshot: Snapshot) -> Material:
    """The material for the snapshot.

    Raises :class:`~groundscribe.revising.errors.RevisionStopped` when the article has no text
    now, or is too long to be rewritten in one answer.
    """
    article = document_markdown(snapshot.document)
    if not article.strip():
        raise RevisionStopped.because("the article has no text to revise")
    if len(article) > MAX_ARTICLE_CHARS:
        raise RevisionStopped(TOO_LONG)
    notes = tuple(note.body for note in snapshot.notes)
    return Material(
        notes=notes,
        article=article,
        sources=choose_sources(snapshot.passages, " ".join([*notes, article])),
    )


__all__ = ["Material", "prepare"]
