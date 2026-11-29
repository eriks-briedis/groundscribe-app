"""What an import may be, in one place."""

from __future__ import annotations

from datetime import timedelta

from groundscribe.sources.limits import MAX_PASTED_CHARS

#: Sources one call may preview.
MAX_ITEMS = 50

#: The text of one item, as characters. The same as pasted text.
MAX_CONTENT_CHARS = MAX_PASTED_CHARS

#: What one call to the protocol endpoint may carry, as bytes. Four such items and their
#: framing fit; more is sent as uploads, which are not part of the call.
MAX_CALL_BYTES = 16 * 1024 * 1024

#: How long a preview can be committed.
PREVIEW_LIFETIME = timedelta(hours=1)

#: How many previews of one user can be waiting to be committed. A new one removes the
#: oldest beyond this, with their bytes.
MAX_LIVE_PREVIEWS = 20

#: How long an uploaded file waits to be named by a preview.
UPLOAD_LIFETIME = timedelta(hours=24)

#: What one user may have staged at once: uploads, and the text of previews.
MAX_STAGED_BYTES = 200 * 1024 * 1024
