"""The ``.env`` loader: what it reads, and that the environment always wins."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundscribe.config import load_env_file


def test_it_reads_the_pairs_a_person_would_write(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text(
        "\n".join(
            [
                "# where things live",
                "GROUNDSCRIBE_DATABASE_URL=sqlite+pysqlite:///var/app.db",
                "",
                "  GROUNDSCRIBE_BLOB_ROOT = var/blobs  ",
                "QUOTED='single'",
                'ALSO_QUOTED="double"',
                "export EXPORTED=yes",
            ]
        ),
        encoding="utf-8",
    )

    assert load_env_file(path, environ={}) == {
        "GROUNDSCRIBE_DATABASE_URL": "sqlite+pysqlite:///var/app.db",
        "GROUNDSCRIBE_BLOB_ROOT": "var/blobs",
        "QUOTED": "single",
        "ALSO_QUOTED": "double",
        "EXPORTED": "yes",
    }


def test_it_leaves_alone_what_the_environment_already_says(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("GROUNDSCRIBE_BLOB_ROOT=from-the-file\n", encoding="utf-8")
    environ = {"GROUNDSCRIBE_BLOB_ROOT": "from-the-environment"}

    load_env_file(path, environ=environ)

    assert environ["GROUNDSCRIBE_BLOB_ROOT"] == "from-the-environment"


def test_it_writes_what_it_read_into_the_environment(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("GROUNDSCRIBE_BLOB_ROOT=from-the-file\n", encoding="utf-8")
    environ: dict[str, str] = {}

    load_env_file(path, environ=environ)

    assert environ["GROUNDSCRIBE_BLOB_ROOT"] == "from-the-file"


def test_a_missing_file_is_not_an_error(tmp_path: Path) -> None:
    assert load_env_file(tmp_path / "nothing-here", environ={}) == {}


def test_a_line_that_is_not_a_pair_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("GROUNDSCRIBE_BLOB_ROOT\n", encoding="utf-8")

    with pytest.raises(ValueError, match="line 1"):
        load_env_file(path, environ={})
