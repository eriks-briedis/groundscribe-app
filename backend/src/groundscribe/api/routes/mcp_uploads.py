"""Files sent ahead of a preview, for what is too large to pass as an argument.

Authenticated by an access key like the rest of ``/mcp``. A coding assistant can
send a file from disk with any HTTP client instead of pasting it through its
own output, and then names it by the id this answers.
"""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from groundscribe.accounts.access_keys import KeyIdentity
from groundscribe.accounts.errors import InvalidInput
from groundscribe.api.body_limit import BodyRule
from groundscribe.api.deps import RuntimeDep, SessionDep
from groundscribe.api.key_access import get_key_identity
from groundscribe.api.source_access import read_upload
from groundscribe.importing.errors import UNREADABLE_FORMAT
from groundscribe.importing.schemas import UploadedFile
from groundscribe.importing.staging import Staging
from groundscribe.sources import naming
from groundscribe.sources.errors import TooLarge
from groundscribe.sources.formats import Format, kind_of
from groundscribe.sources.limits import MAX_UPLOAD_BYTES

router = APIRouter(prefix="/mcp", tags=["mcp"])

#: What a multipart body holds besides the file: boundaries and the other fields.
_MULTIPART_OVERHEAD = 64 * 1024

#: The one route that takes more than the general body limit.
BODY_RULES = (
    BodyRule(re.compile(r"/mcp/uploads"), MAX_UPLOAD_BYTES + _MULTIPART_OVERHEAD, str(TooLarge())),
)

KeyHolder = Annotated[KeyIdentity, Depends(get_key_identity)]


@router.post("/uploads", operation_id="upload_import_file", status_code=201)
def upload_import_file(
    file: Annotated[UploadFile, File()], holder: KeyHolder, session: SessionDep, runtime: RuntimeDep
) -> UploadedFile:
    """Keep a file for 24 hours, to be named by its ``upload_id`` in a preview.

    ``multipart/form-data`` with the part ``file``, up to 25 MB, in a format the
    application reads. Authenticated by an access key, sent as a bearer token.
    """
    file_name = naming.file_name(file.filename or "")
    if kind_of(file_name).format is Format.OTHER:
        raise InvalidInput(UNREADABLE_FORMAT, field="file")
    data = read_upload(file.file)
    if not data:
        raise InvalidInput("The file is empty.", field="file")
    staged = Staging(session, runtime.blobs, clock=runtime.clock).stage_upload(
        holder.user.id, file_name=file_name, data=data
    )
    return UploadedFile(
        upload_id=staged.id,
        file_name=staged.file_name,
        size_bytes=staged.size_bytes,
        content_hash=staged.content_hash,
        expires_at=staged.expires_at,
    )


__all__ = ["BODY_RULES", "router"]
