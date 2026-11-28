"""The ``.env`` loader: what it reads, and that the environment always wins."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundscribe import config
from groundscribe.config import ENV_FILE, load_env_file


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


def test_without_a_path_the_checkouts_file_is_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ENV_FILE).write_text("FROM_THE_CHECKOUT=yes\n", encoding="utf-8")
    monkeypatch.setattr(config, "checkout_root", lambda: tmp_path)

    assert load_env_file(environ={}) == {"FROM_THE_CHECKOUT": "yes"}


def test_an_installed_package_reads_no_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ENV_FILE).write_text("FROM_THE_WORKING_DIRECTORY=yes\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(config, "checkout_root", lambda: None)

    assert load_env_file(environ={}) == {}
