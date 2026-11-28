"""Adding a file: size limits, how many sources, and what a name may be."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

import pytest
from sqlalchemy import func, select

from account_helpers import Browser
from groundscribe.accounts.errors import InvalidInput
from groundscribe.api import source_access
from groundscribe.api.body_limit import MAX_BODY_BYTES, TOO_LARGE
from groundscribe.api.source_access import download
from groundscribe.app.runtime import Runtime
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.sources import naming
from groundscribe.sources.errors import SourceLimitReached, TooLarge
from groundscribe.sources.limits import MAX_UPLOAD_BYTES
from groundscribe.sources.models import Source
from project_helpers import create_project
from source_helpers import pasted, read_sources, replace, segments, sources, upload, uploaded

FILE_TOO_LARGE = {"detail": "Files up to 25 MB can be added."}


def _count(runtime: Runtime, model: type) -> int:
    with runtime.read_transaction() as session:
        return session.execute(select(func.count()).select_from(model)).scalar_one()


def _stored_files(root: Path) -> list[Path]:
    return [path for path in (root / "blobs").rglob("*") if path.is_file()]


# ---------------------------------------------------------------- size


def test_a_file_of_exactly_the_limit_is_accepted(writer: Browser) -> None:
    project = create_project(writer)

    added = uploaded(writer, project["id"], "results.log", b"x" * MAX_UPLOAD_BYTES)

    assert added["revision"]["size_bytes"] == MAX_UPLOAD_BYTES


def test_a_file_one_byte_over_the_limit_is_refused_and_nothing_is_stored(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    project = create_project(writer)
    snapshots = _count(runtime, ArtifactSnapshot)
    files = _stored_files(tmp_path)

    response = upload(writer, project["id"], "results.log", b"x" * (MAX_UPLOAD_BYTES + 1))

    assert (response.status_code, response.json()) == (413, FILE_TOO_LARGE)
    assert sources(writer, project["id"]) == []
    assert _count(runtime, ArtifactSnapshot) == snapshots
    assert _stored_files(tmp_path) == files


def test_a_body_far_over_the_limit_is_refused_before_it_is_read(
    writer: Browser, runtime: Runtime, tmp_path: Path
) -> None:
    project = create_project(writer)
    files = _stored_files(tmp_path)

    response = upload(writer, project["id"], "results.log", b"x" * (MAX_UPLOAD_BYTES + 200_000))

    assert (response.status_code, response.json()) == (413, FILE_TOO_LARGE)
    assert _count(runtime, Source) == 0
    assert _stored_files(tmp_path) == files


def test_a_body_sent_in_chunks_is_stopped_once_it_passes_the_limit(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)
    boundary = "----groundscribe"

    def chunks() -> Iterator[bytes]:
        yield (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="results.log"\r\nContent-Type: text/plain\r\n\r\n'
        ).encode()
        for _ in range(40):
            yield b"x" * 1024 * 1024
        yield f"\r\n--{boundary}--\r\n".encode()

    response = writer.post(
        f"/projects/{project['id']}/sources",
        content=chunks(),
        headers={"content-type": f"multipart/form-data; boundary={boundary}"},
    )

    assert (response.status_code, response.json()) == (413, FILE_TOO_LARGE)
    assert _count(runtime, Source) == 0


def test_the_upload_limit_is_for_adding_and_replacing_files_only(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    over = b"x" * (MAX_BODY_BYTES + 1)

    answers = [
        writer.put(f"/projects/{project['id']}/document", content=over),
        writer.patch(f"/projects/{project['id']}/sources/{added['id']}", content=over),
        writer.post(f"/projects/{project['id']}/sources/{added['id']}/retry", content=over),
        writer.post("/projects", content=over),
    ]

    assert [(a.status_code, a.json()) for a in answers] == [(413, {"detail": TOO_LARGE})] * len(
        answers
    )


def test_a_file_replacing_another_may_be_as_large_as_a_new_one(writer: Browser) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], "results.log", b"x")

    ok = replace(writer, project["id"], added["id"], "results.log", b"y" * MAX_UPLOAD_BYTES)
    refused = replace(
        writer, project["id"], added["id"], "results.log", b"y" * (MAX_UPLOAD_BYTES + 1)
    )

    assert ok.status_code == 201
    assert (refused.status_code, refused.json()) == (413, FILE_TOO_LARGE)
    assert [
        revision["ordinal"]
        for revision in writer.get(f"/projects/{project['id']}/sources/{added['id']}").json()[
            "revisions"
        ]
    ] == [2, 1]


def test_pasted_text_may_be_larger_than_an_ordinary_request_but_not_unbounded(
    writer: Browser,
) -> None:
    project = create_project(writer)
    four_byte_characters = "\U0001f4dd" * 1_000_000

    accepted = pasted(writer, project["id"], "Long notes", four_byte_characters)
    refused = writer.post(
        f"/projects/{project['id']}/sources/text",
        json={"name": "n", "text": "x" * (9 * 1024 * 1024)},
    )

    assert accepted["revision"]["size_bytes"] == 4_000_000
    assert (refused.status_code, refused.json()) == (
        413,
        {"detail": "Pasted text up to 2,000,000 characters can be added."},
    )


def test_the_upload_is_read_in_pieces_and_never_past_the_limit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(source_access, "MAX_UPLOAD_BYTES", 10)
    monkeypatch.setattr(source_access, "_CHUNK", 4)
    file = io.BytesIO(b"x" * 100)

    with pytest.raises(TooLarge):
        source_access.read_upload(file)

    assert file.tell() == 12

    assert source_access.read_upload(io.BytesIO(b"y" * 10)) == b"y" * 10


# ---------------------------------------------------------------- how many


def test_a_project_holds_a_limited_number_of_sources(
    writer: Browser, runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.sources.library.MAX_SOURCES_PER_PROJECT", 2)
    project = create_project(writer)
    other = create_project(writer)
    first = uploaded(writer, project["id"], "eval-run-notes.md", b"x")
    pasted(writer, project["id"], "Call notes", "x")

    refused = [
        upload(writer, project["id"], "design-doc.pdf", b"x"),
        writer.post(f"/projects/{project['id']}/sources/text", json={"name": "n", "text": "x"}),
    ]

    assert [a.status_code for a in refused] == [409, 409]
    assert refused[0].json() == {"detail": str(SourceLimitReached())}
    assert str(SourceLimitReached()) == (
        "A project can hold 200 sources. Remove one to add another."
    )
    assert _count(runtime, Source) == 2
    assert uploaded(writer, other["id"], "design-doc.pdf", b"x")["name"] == "design-doc.pdf"
    replaced = replace(writer, project["id"], first["id"], "eval-run-notes.md", b"y")
    assert replaced.status_code == 201
    assert writer.delete(f"/projects/{project['id']}/sources/{first['id']}").status_code == 204
    assert upload(writer, project["id"], "design-doc.pdf", b"x").status_code == 201


# ---------------------------------------------------------------- names


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("eval-run-notes.md", "eval-run-notes.md"),
        ("../../etc/passwd", "passwd"),
        ("/var/data/notes.md", "notes.md"),
        ("C:\\Users\\writer\\notes.md", "notes.md"),
        ("folder/sub\\notes.md", "notes.md"),
        ("  padded name.md  ", "padded name.md"),
        ("Résumé of the run ß.md", "Résumé of the run ß.md"),
        ("///", "untitled"),
    ],
)
def test_a_file_is_shown_under_its_name_without_any_directory(
    writer: Browser, given: str, shown: str
) -> None:
    project = create_project(writer)

    added = uploaded(writer, project["id"], given, b"x")

    assert added["name"] == shown


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("no\x00te\x07s\n.md", "notes.md"),
        ("two\u2028lines\u2029.md", "twolines.md"),
        ("\x00\x01", "untitled"),
        ("", "untitled"),
        ("tab\there.md", "tabhere.md"),
    ],
)
def test_control_characters_are_not_part_of_a_name(given: str, shown: str) -> None:
    assert naming.file_name(given) == shown


def test_a_typed_title_is_trimmed_freed_of_control_characters_and_limited() -> None:
    assert naming.title("  Call\x00 with\nthe data team  ") == "Call withthe data team"
    for refused in ("", "   ", "\x00\x01", "n" * 201):
        with pytest.raises(InvalidInput, match="1 to 200 characters"):
            naming.title(refused)
    assert naming.title("n" * 200) == "n" * 200


def test_a_very_long_name_is_cut_to_two_hundred_characters_and_keeps_its_extension() -> None:
    long = "n" * 300

    assert naming.file_name(f"{long}.md") == "n" * 197 + ".md"
    assert naming.file_name(long) == "n" * 200
    assert naming.file_name(f"{long}.{'x' * 20}") == "n" * 200


def test_a_long_markdown_name_is_still_read_as_markdown(writer: Browser, runtime: Runtime) -> None:
    project = create_project(writer)
    added = uploaded(writer, project["id"], f"{'n' * 300}.md", b"# Heading\n")
    read_sources(runtime)

    assert len(added["name"]) == 200
    assert segments(writer, project["id"], added["id"])["segments"][0]["kind"] == "heading"


def test_a_name_never_builds_a_path_on_disk(writer: Browser, tmp_path: Path) -> None:
    project = create_project(writer)
    before = set(tmp_path.rglob("*"))

    uploaded(writer, project["id"], "../../escape.md", b"x")

    new = set(tmp_path.rglob("*")) - before
    assert all(path.is_relative_to(tmp_path / "blobs") for path in new)
    assert not list(tmp_path.rglob("escape*"))
    assert all(re.fullmatch(r"[0-9a-f]+", path.name) for path in _stored_files(tmp_path))


def test_a_name_with_characters_outside_ascii_survives_the_download_header(
    writer: Browser,
) -> None:
    project = create_project(writer)
    name = "Résumé of the run ß.md"
    added = uploaded(writer, project["id"], name, b"x")
    assert added["name"] == name

    download = writer.get(f"/projects/{project['id']}/sources/{added['id']}/revisions/1/original")
    header = download.headers["content-disposition"]

    assert header.isascii()
    assert header.startswith('attachment; filename="R_sum__of_the_run__.md"; ')
    assert unquote(header.partition("filename*=UTF-8''")[2]) == name


@pytest.mark.parametrize(
    "name", ["plain.md", "line\r\nbreak: injected.md", 'quote".md', "semi;colon.md", "tab\t.md"]
)
def test_a_name_cannot_break_out_of_the_download_header(name: str) -> None:
    header = download(b"x", name).headers["content-disposition"]

    assert header.startswith('attachment; filename="')
    assert header.count('"') == 2
    assert header.isascii()
    assert "\r" not in header
    assert "\n" not in header
    assert unquote(header.partition("filename*=UTF-8''")[2]) == name


# ---------------------------------------------------------------- the form


def test_a_file_can_be_added_as_an_existing_draft(writer: Browser) -> None:
    project = create_project(writer)

    added = uploaded(writer, project["id"], "old-draft.docx", b"x", role="draft")

    assert added["role"] == "draft"


def test_a_file_is_a_source_unless_it_says_otherwise(writer: Browser) -> None:
    project = create_project(writer)

    assert uploaded(writer, project["id"], "old-draft.docx", b"x")["role"] == "source"


def test_a_role_that_is_neither_source_nor_draft_is_refused_and_nothing_is_stored(
    writer: Browser, runtime: Runtime
) -> None:
    project = create_project(writer)

    response = upload(writer, project["id"], "old-draft.docx", b"x", role="evidence")

    assert response.status_code == 422
    assert _count(runtime, Source) == 0


def test_a_request_without_a_file_is_refused(writer: Browser) -> None:
    project = create_project(writer)

    response = writer.post(f"/projects/{project['id']}/sources", data={"role": "source"})

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("name", "media_type"),
    [
        ("eval-run-notes.md", "text/markdown"),
        ("retrieval-results.csv", "text/csv"),
        ("design-doc.pdf", "application/pdf"),
        (
            "old-draft.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ),
        ("results.log", "text/plain"),
        ("whiteboard-photo.png", "application/octet-stream"),
    ],
)
def test_the_media_type_is_decided_by_the_name_and_not_by_what_the_client_claims(
    writer: Browser, name: str, media_type: str
) -> None:
    project = create_project(writer)

    added = uploaded(writer, project["id"], name, b"x", content_type="application/x-evil")

    assert added["media_type"] == media_type
