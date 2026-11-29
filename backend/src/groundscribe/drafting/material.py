"""Choosing what a draft is written from besides the brief. No model is asked.

The source text is chosen by the rule every request that shows sources shares
(:mod:`groundscribe.sources.selection`). Passages of a draft the writer already
has are never evidence: the start of them is sent as a sample of the writer's
voice and for nothing else.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from groundscribe.drafting.brief import Brief
from groundscribe.drafting.limits import MAX_VOICE_SAMPLE_CHARS
from groundscribe.sources.passages import Passage
from groundscribe.sources.selection import SourceText, choose_sources


@dataclass(frozen=True)
class Material:
    """Everything a draft is written from besides the brief."""

    #: In the order the sources were added; none for a draft without sources.
    sources: tuple[SourceText, ...]
    #: The start of the writer's own drafts, for voice only.
    sample: str | None
    #: Not all of the text of the sources fitted.
    cut: bool

    @property
    def sources_used(self) -> int:
        return len(self.sources)


def choose_material(
    passages: Sequence[Passage], samples: Sequence[Passage], brief: Brief
) -> Material:
    """The text to send, from every passage of the sources and of the writer's drafts."""
    selection = choose_sources(passages, brief.ranking_text)
    return Material(selection.sources, _sample(samples), selection.cut)


def _sample(samples: Sequence[Passage]) -> str | None:
    text = "\n\n".join(passage.text for passage in samples)[:MAX_VOICE_SAMPLE_CHARS].strip()
    return text or None


__all__ = ["Material", "choose_material"]
