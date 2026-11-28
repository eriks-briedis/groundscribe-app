"""Where the application finds its files, in a checkout and installed as a package."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from groundscribe import paths


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The package as it sits in an installation: no checkout around it."""
    package = tmp_path / "site-packages" / "groundscribe"
    package.mkdir(parents=True)
    monkeypatch.setattr(paths, "package_root", lambda: package)
    monkeypatch.setattr(paths, "checkout_root", lambda: None)
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path / "lib")
    return package


@pytest.fixture(autouse=True)
def no_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (paths.DATA_DIR_ENV, paths.PROMPTS_ROOT_ENV, paths.WEB_ROOT_ENV):
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------- the data directory


def test_the_tests_run_from_a_checkout() -> None:
    assert paths.checkout_root() == paths.repo_root()
    assert paths.package_root() == paths.repo_root() / "backend" / "src" / "groundscribe"


def test_in_a_checkout_the_data_directory_is_var() -> None:
    assert paths.data_dir() == paths.repo_root() / "var"


def test_installed_the_data_directory_is_in_the_users_home(
    installed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    assert paths.data_dir() == tmp_path / "home" / ".local" / "share" / "groundscribe"


def test_the_data_directory_can_be_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(paths.DATA_DIR_ENV, f"  {tmp_path / 'data'}  ")

    assert paths.data_dir() == tmp_path / "data"


def test_a_relative_path_is_relative_to_the_checkout() -> None:
    assert paths.local_path("var/elsewhere") == paths.repo_root() / "var" / "elsewhere"


def test_installed_a_relative_path_is_relative_to_the_working_directory(
    installed: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert paths.local_path("data") == tmp_path / "data"


def test_an_absolute_path_is_used_as_given(tmp_path: Path) -> None:
    assert paths.local_path(tmp_path / "data") == tmp_path / "data"


def test_the_data_directory_is_created_closed_to_other_users(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path / "new" / "data"))

    created = paths.ensure_data_dir()

    assert created == tmp_path / "new" / "data"
    assert created.stat().st_mode & 0o777 == 0o700
    assert list(created.iterdir()) == []


def test_an_existing_data_directory_keeps_its_permissions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    existing = tmp_path / "data"
    existing.mkdir(mode=0o750)
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(existing))

    assert paths.ensure_data_dir().stat().st_mode & 0o777 == 0o750


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_data_directory_that_cannot_be_written_is_refused_in_one_sentence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    read_only = tmp_path / "data"
    read_only.mkdir(mode=0o500)
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(read_only))

    with pytest.raises(paths.DataDirectoryNotWritable) as refusal:
        paths.ensure_data_dir()

    message = str(refusal.value)
    assert str(read_only) in message and "not writable" in message
    assert "\n" not in message and paths.DATA_DIR_ENV in message


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_a_data_directory_that_cannot_be_created_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "locked"
    parent.mkdir(mode=0o500)
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(parent / "data"))

    with pytest.raises(paths.DataDirectoryNotWritable):
        paths.ensure_data_dir()


# ---------------------------------------------------------------- what ships with the code


def test_in_a_checkout_shipped_files_are_where_they_are_edited() -> None:
    assert paths.migrations_root() == paths.repo_root() / "backend" / "alembic"
    assert paths.prompts_root() == paths.repo_root() / "prompts"


def test_installed_shipped_files_are_inside_the_package(installed: Path) -> None:
    for name in ("migrations", "prompt_templates"):
        (installed / name).mkdir()

    assert paths.migrations_root() == installed / "migrations"
    assert paths.prompts_root() == installed / "prompt_templates"


def test_the_prompts_root_can_be_moved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(paths.PROMPTS_ROOT_ENV, str(tmp_path))

    assert paths.prompts_root() == tmp_path


def test_the_package_ships_the_directories_the_lookups_expect() -> None:
    """The names in ``pyproject.toml`` and in ``paths`` are the same names."""
    import tomllib

    project = tomllib.loads((paths.repo_root() / "pyproject.toml").read_text(encoding="utf-8"))
    shipped = project["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]

    assert shipped == {
        "backend/alembic": "groundscribe/migrations",
        "prompts": "groundscribe/prompt_templates",
    }


# ---------------------------------------------------------------- the web app


def _build(root: Path) -> Path:
    root.mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html>", encoding="utf-8")
    return root


def test_the_web_root_can_be_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(paths.WEB_ROOT_ENV, str(_build(tmp_path / "web")))

    assert paths.web_root() == tmp_path / "web"


def test_a_web_root_with_no_page_in_it_is_no_web_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(paths.WEB_ROOT_ENV, str(tmp_path))

    assert paths.web_root() is None


def test_installed_the_web_app_is_the_one_inside_the_package(installed: Path) -> None:
    assert paths.web_root() is None

    _build(installed / "web")

    assert paths.web_root() == installed / "web"


def test_in_a_checkout_the_web_app_is_the_frontend_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path)
    assert paths.web_root() is None

    _build(tmp_path / "frontend" / "dist")

    assert paths.web_root() == tmp_path / "frontend" / "dist"
