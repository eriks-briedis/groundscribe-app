"""What the model is given besides the rules: the article, the claims it should look at and the
writer's line. No model is asked.

The article is sent whole, as Markdown, or the review is not made: an editor who read half of
an article cannot say whether it is ready. Of the claims only those that the check did not
find supported are sent, the most serious first: what the writer must settle before
publishing. The sources are not sent.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.claims.enums import ClaimState
from groundscribe.document.markdown import document_markdown
from groundscribe.reviewing.errors import NO_TEXT, TOO_LONG, ReviewStopped
from groundscribe.reviewing.limits import MAX_ARTICLE_CHARS, MAX_CLAIM_CHARS, MAX_CLAIMS
from groundscribe.reviewing.snapshot import Snapshot

#: The claim states an editor is told of, the most serious first. A claim that is supported,
#: or that the writer decided to keep as it is, is not.
UNSETTLED = (
    ClaimState.CONTRADICTED,
    ClaimState.UNSUPPORTED,
    ClaimState.NEEDS_RECHECKING,
    ClaimState.UNCHECKED,
)


@dataclass(frozen=True)
class Flagged:
    """A claim that is not supported, with how the check left it."""

    text: str
    state: ClaimState


@dataclass(frozen=True)
class Material:
    """Everything a review is written from."""

    #: The article at the revision the snapshot read, as Markdown.
    article: str
    #: The claims that are not supported, the most serious first, up to ``MAX_CLAIMS``.
    claims: tuple[Flagged, ...]
    #: How many more there are than are sent.
    claims_left_out: int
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
    rank = {state: number for number, state in enumerate(UNSETTLED)}
    unsettled = sorted(
        (claim for claim in snapshot.claims if claim.state in rank),
        key=lambda claim: rank[claim.state],
    )
    return Material(
        article=article,
        claims=tuple(
            Flagged(_shortened(claim.text), claim.state) for claim in unsettled[:MAX_CLAIMS]
        ),
        claims_left_out=max(0, len(unsettled) - MAX_CLAIMS),
        brief=brief,
    )


def _shortened(text: str) -> str:
    """The claim's words on one line, cut where it passes ``MAX_CLAIM_CHARS``."""
    line = " ".join(text.split())
    return line if len(line) <= MAX_CLAIM_CHARS else f"{line[: MAX_CLAIM_CHARS - 1]}…"


__all__ = ["UNSETTLED", "Flagged", "Material", "prepare"]
