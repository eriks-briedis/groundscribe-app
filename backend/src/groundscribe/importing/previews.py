"""Previewing a batch: judging each item, and staging what committing will need.

Each item is judged on its own first (is there a title, is it text or an upload
that exists, is it a format that is read, is it too long) and then against the
project (is it new, a changed version of a source that is there, or the same).
An item that cannot be imported is rejected with a sentence saying what to
change, and the others are still previewed: one bad file must not cost an agent
the whole call. The server computes every hash itself.

Nothing is added to the project. The items that can be imported are staged
exactly as previewed, so that committing imports those bytes and not whatever
is sent next.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.models import User
from groundscribe.importing.catalogue import Catalogue, Identity, decide
from groundscribe.importing.items import StagedItem
from groundscribe.importing.limits import MAX_CONTENT_CHARS, MAX_ITEMS, PREVIEW_LIFETIME
from groundscribe.importing.models import StagedImport
from groundscribe.importing.schemas import (
    NOTICE,
    ImportPreview,
    PreviewAction,
    PreviewCounts,
    ProjectRef,
    SourceInput,
)
from groundscribe.importing.staging import Staging
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.models import Project
from groundscribe.sources import naming
from groundscribe.sources.formats import TEXT_EXTENSIONS, TEXT_FORMATS, kind_of
from groundscribe.sources.library import SourceLibrary
from groundscribe.sources.limits import MAX_NAME_LENGTH, MAX_SOURCES_PER_PROJECT
from groundscribe.sources.origin import clean_origin
from groundscribe.storage.blob_store import content_hash

_log = event_logger(__name__)


class ImportPreviews:
    """Previews of batches for one project. Bound to a session; never commits."""

    def __init__(
        self, session: Session, staging: Staging, library: SourceLibrary, *, clock: Clock
    ) -> None:
        self._session = session
        self._staging = staging
        self._library = library
        self._clock = clock

    def preview(self, user: User, project: Project, given: Sequence[SourceInput]) -> ImportPreview:
        """Judge ``given`` against ``project`` and keep the batch to be committed."""
        if not 1 <= len(given) <= MAX_ITEMS:
            raise InvalidInput(f"Send between 1 and {MAX_ITEMS} sources in one call.")
        self._staging.purge_expired()
        self._staging.keep_previews_within_the_cap(user.id)
        catalogue = Catalogue(self._library.listing(project))
        seen: dict[tuple[str, str], int] = {}
        claimed: set[str] = set()
        room = MAX_SOURCES_PER_PROJECT - catalogue.size
        items: list[StagedItem] = []
        inline: dict[int, bytes] = {}
        for index, one in enumerate(given):
            item, data = self._inspect(user.id, index, one)
            if item.action is not PreviewAction.REJECTED:
                item = _compared(item, catalogue, seen, claimed, room)
            if item.action is PreviewAction.ADD:
                room -= 1
            if item.action is not PreviewAction.REJECTED and data is not None:
                inline[index] = data
            items.append(item)
        staged_bytes = sum(len(data) for data in inline.values())
        self._staging.make_room(user.id, staged_bytes)
        for item in items:
            if item.action is not PreviewAction.REJECTED:
                self._hold(item, inline.get(item.index))
        return self._stage(user, project, items, staged_bytes)

    def _inspect(
        self, user_id: str, index: int, one: SourceInput
    ) -> tuple[StagedItem, bytes | None]:
        """The item as far as it can be judged on its own, and its bytes when they came inline."""
        shown = naming.without_control(one.title).strip()[:MAX_NAME_LENGTH]
        try:
            title = naming.title(one.title)
        except InvalidInput:
            return StagedItem.rejected(index, shown, _TITLE), None
        if (one.content is None) == (one.upload_id is None):
            reason = _BOTH if one.content is not None else _NEITHER
            return StagedItem.rejected(index, title, reason), None
        try:
            origin = clean_origin(
                location=one.origin,
                revision=one.origin_revision,
                author=one.origin_author,
                recorded_at=one.origin_recorded_at,
            )
        except InvalidInput as refusal:
            return StagedItem.rejected(index, title, str(refusal)), None
        staged = StagedItem(
            index=index,
            title=title,
            action=PreviewAction.ADD,
            origin=origin.location,
            origin_revision=origin.revision,
            origin_author=origin.author,
            origin_recorded_at=origin.recorded_at,
        )
        if one.upload_id is not None:
            return self._named_upload(user_id, staged, one.upload_id), None
        assert one.content is not None
        return self._inline(staged, one.content, one.file_name)

    def _named_upload(self, user_id: str, item: StagedItem, upload_id: str) -> StagedItem:
        upload = self._staging.upload(user_id, upload_id)
        if upload is None:
            return StagedItem.rejected(item.index, item.title, _NO_UPLOAD)
        item.file_name = upload.file_name
        item.snapshot_id = upload.snapshot_id
        item.size_bytes = upload.size_bytes
        item.content_hash = upload.content_hash
        item.format = kind_of(upload.file_name).format.value
        return item

    def _inline(
        self, item: StagedItem, content: str, file_name: str | None
    ) -> tuple[StagedItem, bytes | None]:
        name = naming.file_name(file_name or f"{item.title}.md")
        kind = kind_of(name)
        if kind.format not in TEXT_FORMATS:
            reason = _NOT_TEXT.format(name=name, extensions=", ".join(TEXT_EXTENSIONS))
            return StagedItem.rejected(item.index, item.title, reason), None
        if not content.strip():
            return StagedItem.rejected(item.index, item.title, _EMPTY), None
        if len(content) > MAX_CONTENT_CHARS:
            reason = _TOO_LONG.format(size=len(content), limit=MAX_CONTENT_CHARS)
            return StagedItem.rejected(item.index, item.title, reason), None
        data = content.encode("utf-8")
        item.file_name = name
        item.size_bytes = len(data)
        item.content_hash = content_hash(data)
        item.format = kind.format.value
        return item, data

    def _hold(self, item: StagedItem, data: bytes | None) -> None:
        """Stage the item's bytes: written if they came inline, shared with the upload if not.

        Its own snapshot either way, so that the batch and the upload expire on their own.
        """
        if data is not None:
            item.snapshot_id = self._staging.write(data).id
        else:
            assert item.snapshot_id is not None
            item.snapshot_id = self._staging.share(item.snapshot_id).id

    def _stage(
        self, user: User, project: Project, items: list[StagedItem], staged_bytes: int
    ) -> ImportPreview:
        now = self._clock()
        row = StagedImport(
            id=uuid.uuid4().hex,
            user_id=user.id,
            project_id=project.id,
            items=[item.model_dump(mode="json") for item in items],
            staged_bytes=staged_bytes,
            created_at=now,
            expires_at=now + PREVIEW_LIFETIME,
        )
        self._session.add(row)
        self._session.flush()
        counts = PreviewCounts(
            add=_count(items, PreviewAction.ADD),
            update=_count(items, PreviewAction.UPDATE),
            unchanged=_count(items, PreviewAction.UNCHANGED),
            rejected=_count(items, PreviewAction.REJECTED),
        )
        _log.info(
            "import.previewed",
            Correlation(user_id=user.id, project_id=project.id),
            items=len(items),
            **counts.model_dump(),
        )
        return ImportPreview(
            import_id=row.id,
            project=ProjectRef(id=project.id, title=project.title),
            expires_at=row.expires_at,
            items=[item.previewed() for item in items],
            counts=counts,
            notice=NOTICE,
        )


def _compared(
    item: StagedItem,
    catalogue: Catalogue,
    seen: dict[tuple[str, str], int],
    claimed: set[str],
    room: int,
) -> StagedItem:
    """The item judged against the project and the items before it in the batch."""
    identity = Identity(item.origin, item.title)
    if identity.key in seen:
        reason = _REPEAT.format(first=seen[identity.key], same=identity.described)
        return StagedItem.rejected(item.index, item.title, reason)
    assert item.content_hash is not None
    found = catalogue.find(identity, item.content_hash, claimed)
    action = decide(found, item.content_hash)
    if action is PreviewAction.ADD and room <= 0:
        return StagedItem.rejected(
            item.index, item.title, _FULL.format(limit=MAX_SOURCES_PER_PROJECT)
        )
    seen[identity.key] = item.index
    item.action = action
    item.source_id = None if found is None else found[0].id
    return item


def _count(items: list[StagedItem], action: PreviewAction) -> int:
    return sum(item.action is action for item in items)


_TITLE = f"The title must be 1 to {MAX_NAME_LENGTH} characters long."
_BOTH = "Give either content or upload_id, not both."
_NEITHER = "Give the text as content, or a file as upload_id."
_NO_UPLOAD = (
    "No upload with that upload_id exists. Uploads are kept for 24 hours; upload the file again."
)
_NOT_TEXT = (
    "The file_name {name} does not end in a text format that can be given as content "
    "({extensions}). Send a PDF or a Word file as an upload."
)
_EMPTY = "The content is empty."
_TOO_LONG = (
    "The content is {size:,} characters and the limit is {limit:,}. Send it as an upload instead."
)
_REPEAT = "Item {first} in this call has the same {same}. Send each source once."
_FULL = (
    "The project already holds {limit} sources, so this one cannot be added. "
    "Remove a source in the web app first."
)

__all__ = ["ImportPreviews"]
