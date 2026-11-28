"""Where the application finds its files, in a checkout and installed as a package.

Two kinds of file are located here.

**What ships with the application**: the migrations, the prompt templates and
the built web app. An installed package carries them inside itself; a checkout
keeps them where a person edits them (``backend/alembic``, ``prompts``,
``frontend/dist``). Each lookup prefers the packaged copy and falls back to the
checkout, so the same code runs from either without being told which it is.

**What an installation writes**: the database, the blobs and the keys, all under
one data directory.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

#: Environment variable naming the directory everything this installation
#: writes lives under.
DATA_DIR_ENV = "GROUNDSCRIBE_DATA_DIR"

#: Environment variable that overrides the default prompts directory.
PROMPTS_ROOT_ENV = "GROUNDSCRIBE_PROMPTS_ROOT"

#: Environment variable naming the directory of the built web app.
WEB_ROOT_ENV = "GROUNDSCRIBE_WEB_ROOT"

#: File names inside the data directory.
DATABASE_FILENAME = "groundscribe.db"
BLOBS_DIRNAME = "blobs"
KEYS_DIRNAME = "keys"

#: What marks the directory three levels up as a checkout rather than whatever
#: happens to contain an installed package.
_CHECKOUT_MARKER = "pyproject.toml"

#: Directory names inside the installed package (see ``pyproject.toml``).
_PACKAGED_MIGRATIONS = "migrations"
_PACKAGED_PROMPTS = "prompt_templates"
_PACKAGED_WEB = "web"


class DataDirectoryNotWritable(Exception):
    """The data directory cannot be created or written to."""


def package_root() -> Path:
    """The installed ``groundscribe`` package directory."""
    return Path(__file__).resolve().parent


def repo_root() -> Path:
    """The checkout root: ``backend/src/groundscribe/paths.py``, three levels up.

    Only meaningful in a checkout; ask :func:`checkout_root` when the code may
    be running installed.
    """
    return Path(__file__).resolve().parents[3]


def checkout_root() -> Path | None:
    """The checkout this code runs from, or ``None`` when it is installed as a package."""
    root = repo_root()
    return root if (root / _CHECKOUT_MARKER).is_file() else None


def local_path(value: str | Path) -> Path:
    """A configured path, made absolute.

    A relative one is relative to the checkout, so the API, the worker and a
    migration agree on it wherever each was started; installed, it is relative
    to the working directory.
    """
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (checkout_root() or Path.cwd()) / path


def data_dir() -> Path:
    """The directory the database, the blobs and the keys live under by default.

    ``var/`` inside a checkout. Installed, a directory in the user's home: the
    working directory would put the data wherever the command happened to be
    typed.
    """
    configured = os.environ.get(DATA_DIR_ENV, "").strip()
    if configured:
        return local_path(configured)
    checkout = checkout_root()
    if checkout is not None:
        return checkout / "var"
    return Path.home() / ".local" / "share" / "groundscribe"


def ensure_data_dir() -> Path:
    """Create the data directory if needed and prove it can be written to.

    Checked by writing rather than by reading permission bits: a read-only
    mount and a volume owned by another user both look writable until tried.
    A directory created here is closed to other users of the machine: it holds
    the database and everything people have written.
    """
    directory = data_dir()
    try:
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.TemporaryFile(dir=directory):
            pass
    except OSError as exc:
        raise DataDirectoryNotWritable(
            f"The data directory {directory} is not writable by this user; "
            f"fix its ownership or choose another with --data-dir or {DATA_DIR_ENV}."
        ) from exc
    return directory


def _shipped(packaged: str, in_checkout: str) -> Path:
    """A directory that ships with the application: the packaged copy, else the checkout's."""
    inside = package_root() / packaged
    return inside if inside.is_dir() else repo_root() / in_checkout


def migrations_root() -> Path:
    """Directory holding the Alembic environment and its revisions."""
    return _shipped(_PACKAGED_MIGRATIONS, "backend/alembic")


def prompts_root() -> Path:
    """Directory holding ``<template_id>/vN.jinja2`` + ``metadata.yaml``."""
    override = os.environ.get(PROMPTS_ROOT_ENV)
    return Path(override) if override else _shipped(_PACKAGED_PROMPTS, "prompts")


def web_root() -> Path | None:
    """Directory holding the built web app, or ``None`` if it has not been built."""
    configured = os.environ.get(WEB_ROOT_ENV, "").strip()
    root = local_path(configured) if configured else _shipped(_PACKAGED_WEB, "frontend/dist")
    return root if (root / "index.html").is_file() else None


__all__ = [
    "BLOBS_DIRNAME",
    "DATABASE_FILENAME",
    "DATA_DIR_ENV",
    "KEYS_DIRNAME",
    "PROMPTS_ROOT_ENV",
    "WEB_ROOT_ENV",
    "DataDirectoryNotWritable",
    "checkout_root",
    "data_dir",
    "ensure_data_dir",
    "local_path",
    "migrations_root",
    "package_root",
    "prompts_root",
    "repo_root",
    "web_root",
]
