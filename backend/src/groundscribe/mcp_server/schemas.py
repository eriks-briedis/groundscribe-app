"""What the tools that list and read answer.

The import tools answer with :mod:`groundscribe.importing.schemas`.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from groundscribe.sources.enums import RevisionStatus


class ProjectEntry(BaseModel):
    id: str
    title: str
    updated_at: datetime
    article_count: int = Field(description="Articles in the project.")
    source_count: int = Field(description="Sources in the project, whatever their role or state.")


class ProjectList(BaseModel):
    projects: list[ProjectEntry] = Field(description="The caller's projects, newest first.")


class CreatedProject(BaseModel):
    id: str
    title: str


class SourceEntry(BaseModel):
    """A source and its current revision."""

    id: str
    title: str
    origin: str | None = Field(
        description=(
            "Where the original lives, as whoever imported it said. "
            "Null for a file added in the web app."
        )
    )
    format: str = Field(
        description="How its text is read: markdown, plain, csv, tsv, pdf, docx or other."
    )
    status: RevisionStatus = Field(
        description=(
            "processing: the text is still being read. ready: it can be read, searched and "
            "checked against. unreadable: the file has no text to read, see status_detail. "
            "failed: reading broke, see status_detail."
        )
    )
    status_detail: str | None
    char_count: int = Field(description="Characters of extracted text. 0 until it is ready.")
    content_hash: str = Field(description="SHA-256 of the original, in lower-case hex.")
    revision: int = Field(description="The current revision, counted from 1.")
    origin_revision: str | None
    updated_at: datetime


class SourceList(BaseModel):
    sources: list[SourceEntry] = Field(
        description="The project's sources that are evidence, oldest first."
    )


class SourceContent(SourceEntry):
    """A source with a stretch of its extracted text."""

    origin_author: str | None
    origin_recorded_at: datetime | None
    text: str = Field(
        description="The extracted text from offset, at most limit characters. Empty until ready."
    )
    total_chars: int = Field(description="The length of the whole extracted text.")
    truncated: bool = Field(description="Whether the text goes on past what was returned.")


__all__ = [
    "CreatedProject",
    "ProjectEntry",
    "ProjectList",
    "SourceContent",
    "SourceEntry",
    "SourceList",
]
