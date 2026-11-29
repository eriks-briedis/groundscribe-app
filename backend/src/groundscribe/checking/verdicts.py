"""Asking the model what the sources say about each claim, and not believing it blindly.

The model chooses a verdict, a passage and a quotation from that passage. The
code then checks every part it can: the passage must be one that was shown for
that claim, the quotation must be in it, and a figure of the claim that the
passage does not state turns "supported" into "not supported". What cannot be
verified is never linked.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

from groundscribe.checking.limits import (
    CLAIMS_PER_CALL,
    MAX_PASSAGE_CHARS,
    VERDICT_CHARS_PER_CALL,
)
from groundscribe.checking.numbers import first_missing
from groundscribe.checking.retrieval import Subject
from groundscribe.checking.schemas import Verdict, Verdicts
from groundscribe.checking.snapshot import Segment
from groundscribe.claims.enums import CheckOutcome, ClaimKind, EvidenceStance
from groundscribe.claims.hashing import normalise
from groundscribe.connections.targets import PreparedModel
from groundscribe.provenance import models

CHECK_CLAIMS_TEMPLATE = "check_claims"

NO_PASSAGE = "No passage in the supplied sources mentions this."
UNVERIFIED = "The model pointed to a passage that could not be verified, so no link was made."
NOT_FACTUAL = "This reads as opinion or interpretation, so it was not checked against the sources."

_NOT_SUPPORTED_SUMMARY = "Checked: not supported by the supplied sources."


@dataclass(frozen=True)
class Link:
    """The passage a verdict rests on, and the words of it that show why."""

    segment: Segment
    quote: str
    stance: EvidenceStance


@dataclass(frozen=True)
class Judgement:
    """What a check found out about one claim or proposal, ready to be recorded."""

    subject: Subject
    outcome: CheckOutcome
    reason: str
    kind: ClaimKind
    #: One sentence for the claim's history.
    summary: str
    link: Link | None = None

    @property
    def not_factual(self) -> bool:
        """The text is opinion, interpretation or the like: there is nothing to check."""
        return self.outcome is CheckOutcome.UNCHECKED


@dataclass(frozen=True)
class Judged:
    judgements: list[Judgement]
    #: Claims sent to the model that it gave no usable verdict for.
    unjudged: int


def no_passage(subject: Subject) -> Judgement:
    """The outcome for a claim that no passage of the sources mentions."""
    return _unsupported(subject, NO_PASSAGE)


def batches(subjects: Sequence[Subject]) -> list[list[Subject]]:
    """``subjects`` in the groups sent together, in order, each within the size limits.

    A claim whose passages alone exceed the limit is sent with the best of them
    that fit, and never with other claims.
    """
    groups: list[list[Subject]] = []
    size = 0
    for subject in subjects:
        fitted = _fitted(subject)
        weight = sum(len(_shown(segment)) for segment in fitted.candidates)
        if (
            not groups
            or len(groups[-1]) >= CLAIMS_PER_CALL
            or size + weight > VERDICT_CHARS_PER_CALL
        ):
            groups.append([])
            size = 0
        groups[-1].append(fitted)
        size += weight
    return groups


async def judge(
    prepared: PreparedModel, operation: models.Operation, group: Sequence[Subject]
) -> Judged:
    """Ask the model about ``group`` (from :func:`batches`) and verify its answer.

    Raises :class:`~groundscribe.llm.generation.GenerationFailed`.
    """
    ids = {f"C{number}": subject for number, subject in enumerate(group, start=1)}
    labelled: dict[str, dict[str, Segment]] = {}
    shown: list[dict[str, object]] = []
    label = 0
    for claim_id, subject in ids.items():
        labelled[claim_id] = {}
        passages: list[dict[str, object]] = []
        for segment in subject.candidates:
            label += 1
            labelled[claim_id][f"P{label}"] = segment
            passages.append(
                {
                    "label": f"P{label}",
                    "source": segment.source_name,
                    "location": segment.location,
                    "text": _shown(segment),
                    "cut": len(segment.text) > MAX_PASSAGE_CHARS,
                }
            )
        shown.append({"id": claim_id, "text": subject.text, "passages": passages})
    result = await prepared.generator.generate(
        operation,
        prepared.target,
        template_id=CHECK_CLAIMS_TEMPLATE,
        variables={"claims": shown},
        schema=Verdicts,
    )
    answered: dict[str, Verdict] = {}
    for verdict in result.value.verdicts:
        if verdict.claim in ids:
            answered.setdefault(verdict.claim, verdict)
    return Judged(
        [
            _judgement(ids[claim_id], verdict, labelled[claim_id])
            for claim_id, verdict in answered.items()
        ],
        unjudged=len(ids) - len(answered),
    )


def _judgement(subject: Subject, verdict: Verdict, passages: dict[str, Segment]) -> Judgement:
    reason = " ".join(verdict.reason.split())
    reason = reason if reason.endswith(".") else f"{reason}."
    if verdict.verdict == "not_supported":
        return _unsupported(subject, reason)
    if verdict.verdict == "not_factual":
        kind = ClaimKind.UNKNOWN if verdict.kind == "factual" else ClaimKind(verdict.kind)
        return Judgement(
            subject,
            CheckOutcome.UNCHECKED,
            NOT_FACTUAL,
            kind,
            "Checked: read as opinion or interpretation.",
        )
    segment = passages.get(verdict.passage or "")
    quote = (verdict.quote or "").strip()
    if segment is None or not quote or normalise(quote) not in normalise(segment.text):
        return _unsupported(subject, UNVERIFIED)
    where = f"{segment.source_name}, {segment.location}"
    if verdict.verdict == "contradicted":
        return Judgement(
            subject,
            CheckOutcome.CONTRADICTED,
            reason,
            ClaimKind.FACTUAL,
            f"Checked: contradicted by {where}.",
            Link(segment, quote, EvidenceStance.CONTRADICTS),
        )
    missing = first_missing(subject.text, segment.text)
    if missing is not None:
        return _unsupported(subject, f"The linked passage does not contain the figure {missing}.")
    return Judgement(
        subject,
        CheckOutcome.EVIDENCE_LINKED,
        reason,
        ClaimKind.FACTUAL,
        f"Checked: supported by {where}.",
        Link(segment, quote, EvidenceStance.SUPPORTS),
    )


def _unsupported(subject: Subject, reason: str) -> Judgement:
    return Judgement(
        subject, CheckOutcome.UNSUPPORTED, reason, ClaimKind.FACTUAL, _NOT_SUPPORTED_SUMMARY
    )


def _shown(segment: Segment) -> str:
    """The passage as the model sees it.

    A passage over the limit is cut after its first characters. Choosing the
    part that matches the claim best would serve the model better, and this is
    the simple version of it.
    """
    return segment.text[:MAX_PASSAGE_CHARS]


def _fitted(subject: Subject) -> Subject:
    """``subject`` with only as many passages as one call may carry; the first always stays."""
    kept: list[Segment] = []
    size = 0
    for segment in subject.candidates:
        size += len(_shown(segment))
        if kept and size > VERDICT_CHARS_PER_CALL:
            break
        kept.append(segment)
    return replace(subject, candidates=tuple(kept))


__all__ = [
    "CHECK_CLAIMS_TEMPLATE",
    "NOT_FACTUAL",
    "NO_PASSAGE",
    "UNVERIFIED",
    "Judged",
    "Judgement",
    "Link",
    "batches",
    "judge",
    "no_passage",
]
