"""What the model must return, one schema per kind of call."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from groundscribe.checking.limits import MAX_DETECTED_QUOTE_CHARS, MAX_REASON_CHARS


class DetectedClaim(BaseModel):
    """A factual assertion: the block it is in and its exact words."""

    block_id: str
    quote: str = Field(min_length=1, max_length=MAX_DETECTED_QUOTE_CHARS)


class DetectedClaims(BaseModel):
    claims: list[DetectedClaim]


#: Trimmed before its length is judged, so a reply of spaces is refused as empty.
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REASON_CHARS)
]


class Verdict(BaseModel):
    """What the passages shown for one claim say about it."""

    #: The id the claim was given in the prompt (``C1``).
    claim: str
    verdict: Literal["supported", "contradicted", "not_supported", "not_factual"]
    #: The label of the passage that settles it (``P1``); ``None`` unless supported or contradicted.
    passage: str | None
    #: Words copied exactly from that passage.
    quote: str | None
    reason: Reason
    kind: Literal["factual", "opinion", "interpretation", "quotation", "figurative"]


class Verdicts(BaseModel):
    verdicts: list[Verdict]
