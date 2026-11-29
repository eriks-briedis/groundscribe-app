"""The shapes the draft routes accept and return."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from groundscribe.api.source_schemas import Text
from groundscribe.drafting.brief import DraftLength
from groundscribe.drafting.limits import (
    MAX_NOTES_CHARS,
    MAX_POINTERS_CHARS,
    MAX_READER_CHARS,
    MAX_VOICE_CHARS,
)
from groundscribe.sources.limits import MAX_SOURCES_PER_PROJECT

#: Free text the writer enters, stripped before its length is measured.
Pointers = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_POINTERS_CHARS)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTES_CHARS)]
Reader = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_READER_CHARS)]
Voice = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_VOICE_CHARS)]


class DraftRequest(BaseModel):
    """What the writer asks of a draft. Every part is optional."""

    #: What the article should say.
    pointers: Pointers | None = None
    #: The writer's own reactions, interpretation and experience.
    notes: Notes | None = None
    #: Who the article is for.
    reader: Reader | None = None
    length: DraftLength = DraftLength.MEDIUM
    #: Guidance on how the article should sound.
    voice: Voice | None = None
    #: The sources to draw on: ``null`` is every source that has been read, an
    #: empty list is none.
    source_ids: Annotated[list[Text], Field(max_length=MAX_SOURCES_PER_PROJECT)] | None = None

    #: An entry that is empty once stripped is the same as none.
    @field_validator("pointers", "notes", "reader", "voice")
    @classmethod
    def _empty_is_none(cls, entered: str | None) -> str | None:
        return entered or None


class DraftStarted(BaseModel):
    """The job to follow, at ``GET /jobs/{job_id}/events``."""

    job_id: str


class LastDraft(BaseModel):
    """The newest draft of the article that has ended, written or failed."""

    job_id: str
    finished_at: datetime
    #: What it was made from, as asked.
    brief: DraftRequest
    #: Why it stopped, as a sentence for the writer; ``null`` when it was written.
    error: str | None
    #: The article as Markdown; ``null`` when it failed.
    markdown: str | None
    #: Zero when it failed.
    words: int
    #: How many sources had text sent to the model.
    sources_used: int
    #: Not all of the text of the sources fitted.
    sources_cut: bool


class DraftState(BaseModel):
    """Where drafting the article stands."""

    #: A draft that is waiting or running.
    running_job_id: str | None
    last: LastDraft | None


__all__ = ["DraftRequest", "DraftStarted", "DraftState", "LastDraft"]
