"""What the source tests share: files built in memory, and the routes as a browser calls them."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from collections.abc import Callable
from typing import Any

from docx import Document
from docx.document import Document as WordDocument
from pypdf import PdfReader, PdfWriter

from account_helpers import Browser, ClientResponse
from groundscribe.app.runtime import Runtime
from groundscribe.claims.staleness import EvidenceWatcher
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.sources.extract.result import Extraction
from groundscribe.sources.extraction_job import EXTRACT_SOURCE, extract_source, fail_extraction
from groundscribe.sources.watching import SourceWatcher

# ---------------------------------------------------------------- what an extractor owes


def assert_located(extraction: Extraction) -> None:
    """Every segment is exactly the text between its offsets, and they run in order."""
    previous_end = 0
    for segment in extraction.segments:
        assert extraction.text[segment.char_start : segment.char_end] == segment.text
        assert previous_end <= segment.char_start < segment.char_end
        previous_end = segment.char_end
    assert previous_end <= len(extraction.text)


# ---------------------------------------------------------------- files


def pdf(*pages: str) -> bytes:
    """A PDF with one page per argument; ``\\n`` in a page's text is a line break in it."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{4 + 2 * i} 0 R' for i in range(len(pages)))}] "
        f"/Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for number, text in enumerate(pages):
        escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream = f"BT /F1 12 Tf 72 720 Td ({escaped.replace(chr(10), '\\n')}) Tj ET".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {5 + 2 * number} 0 R "
            f"/Resources << /Font << /F1 3 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n%b\nendstream" % (len(stream), stream))
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%b\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return out


def encrypted(pdf_bytes: bytes, password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf_bytes)))
    writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def docx(build: Callable[[WordDocument], object]) -> bytes:
    """A Word file: ``build`` is called with the new ``Document`` and fills it."""
    document = Document()
    build(document)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


WORD_NAMESPACE = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def docx_body(body_xml: str, *, without: tuple[str, ...] = ()) -> bytes:
    """A Word file whose document is ``body_xml``, made by python-docx and then rewritten.

    ``without`` names parts of the package to leave out, with what points at them.
    Hand-written XML reaches what python-docx's own API cannot be made to write:
    tracked changes, content controls, fields.
    """
    saved = io.BytesIO()
    Document().save(saved)
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(saved.getvalue())) as package,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as rewritten,
    ):
        for member in package.infolist():
            if member.filename in without:
                continue
            content = package.read(member.filename)
            if member.filename == "word/document.xml":
                content = (
                    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                    f'<w:document xmlns:w="{WORD_NAMESPACE}"><w:body>{body_xml}</w:body>'
                    "</w:document>"
                ).encode()
            elif member.filename in ("[Content_Types].xml", "word/_rels/document.xml.rels"):
                content = _without_references(content, without)
            rewritten.writestr(member, content)
    return out.getvalue()


def _without_references(xml: bytes, parts: tuple[str, ...]) -> bytes:
    """``xml``, a content-types or relationships part, without the entries for ``parts``."""
    text = xml.decode()
    for part in parts:
        name = part.removeprefix("word/")
        text = re.sub(rf"<Override[^>]*PartName=\"/{re.escape(part)}\"[^>]*/>", "", text)
        text = re.sub(rf"<Relationship [^>]*Target=\"{re.escape(name)}\"[^>]*/>", "", text)
    return text.encode()


def zipped(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return out.getvalue()


# ---------------------------------------------------------------- the routes


def upload(
    browser: Browser,
    project_id: str,
    name: str,
    data: bytes,
    *,
    role: str | None = None,
    content_type: str = "application/octet-stream",
) -> ClientResponse:
    return browser.post(
        f"/projects/{project_id}/sources",
        files={"file": (name, data, content_type)},
        data={"role": role} if role else None,
    )


def uploaded(
    browser: Browser, project_id: str, name: str, data: bytes, **options: Any
) -> dict[str, Any]:
    """An upload that must succeed."""
    response = upload(browser, project_id, name, data, **options)
    assert response.status_code == 201, response.text
    return dict(response.json())


def pasted(browser: Browser, project_id: str, name: str, text: str, **body: Any) -> dict[str, Any]:
    response = browser.post(
        f"/projects/{project_id}/sources/text", json={"name": name, "text": text, **body}
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def replace(
    browser: Browser, project_id: str, source_id: str, file_name: str, data: bytes, **fields: str
) -> ClientResponse:
    return browser.post(
        f"/projects/{project_id}/sources/{source_id}/revisions",
        files={"file": (file_name, data, "application/octet-stream")},
        data=fields or None,
    )


def sources(browser: Browser, project_id: str) -> list[dict[str, Any]]:
    response = browser.get(f"/projects/{project_id}/sources")
    assert response.status_code == 200, response.text
    return list(response.json())


def source(browser: Browser, project_id: str, source_id: str) -> dict[str, Any]:
    response = browser.get(f"/projects/{project_id}/sources/{source_id}")
    assert response.status_code == 200, response.text
    return dict(response.json())


def segments(
    browser: Browser, project_id: str, source_id: str, ordinal: int = 1, **query: int
) -> dict[str, Any]:
    response = browser.get(
        f"/projects/{project_id}/sources/{source_id}/revisions/{ordinal}/segments", params=query
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


# ---------------------------------------------------------------- the worker


def extraction_worker(
    runtime: Runtime, *, watcher: SourceWatcher | None = None, **options: Any
) -> Worker:
    """A worker that reads sources against ``runtime``'s database and storage.

    As the served application's does, it tells the claims that rest on a source
    when a new revision of it has been read, unless the test brings a watcher.
    """

    async def handle(context: JobContext) -> JobOutcome:
        return await extract_source(
            context,
            blobs=runtime.blobs,
            clock=runtime.clock,
            watcher=watcher or EvidenceWatcher(runtime.clock),
        )

    return Worker(
        transaction=runtime.transaction,
        handlers={EXTRACT_SOURCE: handle},
        on_failed={EXTRACT_SOURCE: fail_extraction},
        **options,
    )


def read_sources(runtime: Runtime, *, watcher: SourceWatcher | None = None) -> None:
    """Run every queued reading to its end, from a test that is not async."""
    asyncio.run(extraction_worker(runtime, watcher=watcher).run_until_idle())


__all__ = [
    "assert_located",
    "docx",
    "docx_body",
    "encrypted",
    "extraction_worker",
    "pasted",
    "pdf",
    "read_sources",
    "replace",
    "segments",
    "source",
    "sources",
    "upload",
    "uploaded",
    "zipped",
]
