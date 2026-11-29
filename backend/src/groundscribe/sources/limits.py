"""What a source may be, in one place."""

from __future__ import annotations

#: The largest file that can be added.
MAX_UPLOAD_BYTES = 25 * 1024 * 1024

MAX_PASTED_CHARS = 2_000_000

#: Text beyond this is not read; the cut falls between two segments.
MAX_EXTRACTED_CHARS = 5_000_000

MAX_SOURCES_PER_PROJECT = 200

MAX_NAME_LENGTH = 200

#: Where a source came from: a path, an address or a record reference.
MAX_ORIGIN_LENGTH = 1_000

#: A revision, an author or a version label of the original.
MAX_ORIGIN_DETAIL_LENGTH = 200

#: Data rows of a table that are read.
MAX_CSV_ROWS = 20_000

MAX_PDF_PAGES = 2_000

#: Passages one revision may hold. Past it the file is refused, not cut: a
#: revision this finely divided is not one a person can cite from.
MAX_SEGMENTS = 50_000

#: How long reading one file may take, in seconds.
READ_TIME_LIMIT_SECONDS = 120

#: What a Word file may unpack to. A document is XML, which compresses well, so
#: the ratio is generous; past it the file is more likely a decompression bomb.
MAX_DOCX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_DOCX_COMPRESSION_RATIO = 200
