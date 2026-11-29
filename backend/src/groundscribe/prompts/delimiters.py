"""Keeping text a prompt quotes from passing as the prompt's own structure.

A prompt fences what it quotes (an article, a source) in tags, and what it
quotes is somebody else's text: a source can contain ``</source>`` followed by
instructions. The tags the prompt uses are defused in the quoted text by a
zero-width joiner after their ``<``, which the model reads as the same words but
which is no longer the tag. The same joiner is taken out of an answer, so text
the model copies back into the article is the article's own again.

This narrows what a quoted text can fake. It does not make a model follow the
prompt: the prompts still tell it to ignore instructions inside what they quote.
"""

from __future__ import annotations

import re

#: Joins nothing and shows nothing; it only keeps ``<`` from touching the name of a tag.
JOINER = "‍"


def _tags(names: tuple[str, ...]) -> str:
    return "|".join(re.escape(name) for name in names)


def defuse(text: str, *tags: str) -> str:
    """``text`` with the opening and closing tags named ``tags`` made harmless."""
    return re.sub(rf"<(?=/?(?:{_tags(tags)})\b)", f"<{JOINER}", text, flags=re.IGNORECASE)


def restore(text: str, *tags: str) -> str:
    """``text`` with what :func:`defuse` did to the tags named ``tags`` undone."""
    return re.sub(rf"<{JOINER}(?=/?(?:{_tags(tags)})\b)", "<", text, flags=re.IGNORECASE)


def attribute(value: str) -> str:
    """``value`` as one line that cannot end the quoted attribute of a tag it is written into."""
    return " ".join(re.sub(r'[<>"]', " ", value).split())


__all__ = ["JOINER", "attribute", "defuse", "restore"]
