"""Assembling a runtime against the local installation.

Configuration is environment-driven so the same build can be pointed at a
different database, blob root or key root without a code change.

No model is configured here. Which endpoint a call goes to is a stored choice
its owner made, never a property of the process.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from sqlalchemy.engine import Engine

from groundscribe.accounts.context import utc_now
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.settings import AccountSettings
from groundscribe.app.runtime import Runtime
from groundscribe.db import create_engine
from groundscribe.jobs.worker import JobHandler
from groundscribe.paths import repo_root
from groundscribe.privacy.encryption import (
    BLOBS_KEY_NAME,
    SECRETS_KEY_NAME,
    EncryptedBlobStore,
    KeyFileStore,
    SecretBox,
)
from groundscribe.prompts import PromptStore, prompts_root
from groundscribe.storage.blob_store import BlobStorage, BlobStore

#: Where the database lives.
DATABASE_URL_ENV = "GROUNDSCRIBE_DATABASE_URL"
DEFAULT_DATABASE_URL = "sqlite+pysqlite:///var/groundscribe.db"

#: Where content-addressed artefact bytes are written.
BLOB_ROOT_ENV = "GROUNDSCRIBE_BLOB_ROOT"
DEFAULT_BLOB_ROOT = "var/blobs"

#: Where encryption keys live: beside the data they protect, never inside it.
KEY_ROOT_ENV = "GROUNDSCRIBE_KEY_ROOT"
DEFAULT_KEY_ROOT = "var/keys"

#: Set to turn on encryption at rest for stored artefact content.
#:
#: Off by default, deliberately: switching it on for an installation that
#: already has blobs would make every one of them unreadable.
ENCRYPT_BLOBS_ENV = "GROUNDSCRIBE_ENCRYPT_BLOBS"

_SQLITE_FILE_PREFIX = "sqlite+pysqlite:///"


def _setting(name: str, default: str) -> str:
    """An environment setting, with whitespace treated as unset."""
    return os.environ.get(name, "").strip() or default


def _local_path(value: str) -> Path:
    """A configured path; a relative one is relative to the checkout."""
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def database_url() -> str:
    """The database this installation uses.

    A relative SQLite file is anchored to the checkout rather than to wherever
    the process was started, so the API, the worker and a migration all open the
    same file.
    """
    url = _setting(DATABASE_URL_ENV, DEFAULT_DATABASE_URL)
    location = url.removeprefix(_SQLITE_FILE_PREFIX)
    if location == url or not location or location.startswith(("/", ":memory:")):
        return url
    return f"{_SQLITE_FILE_PREFIX}{_local_path(location)}"


@lru_cache(maxsize=1)
def engine() -> Engine:
    """The process's database engine, built once: it owns a connection pool."""
    return create_engine(database_url())


def blob_storage(blob_root: Path, key_root: Path) -> BlobStorage:
    """The bytes store, encrypted if this deployment asked for it."""
    blobs = BlobStore(blob_root)
    if not os.environ.get(ENCRYPT_BLOBS_ENV, "").strip():
        return blobs
    return EncryptedBlobStore(blobs, KeyFileStore(key_root, name=BLOBS_KEY_NAME))


@lru_cache(maxsize=1)
def build_runtime() -> Runtime:
    """The application's collaborators, against the local installation."""
    key_root = _local_path(_setting(KEY_ROOT_ENV, DEFAULT_KEY_ROOT))
    blob_root = _local_path(_setting(BLOB_ROOT_ENV, DEFAULT_BLOB_ROOT))
    return Runtime(
        engine=engine(),
        blobs=blob_storage(blob_root, key_root),
        prompts=PromptStore(prompts_root()),
        secrets=SecretBox(KeyFileStore(key_root, name=SECRETS_KEY_NAME)),
        clock=utc_now,
        passwords=Passwords(),
        account_settings=AccountSettings.from_env(),
    )


#: Every kind of job this application can run, by name.
#:
#: The one place a handler is registered: a kind that is enqueued but missing
#: here fails loudly when a worker claims it.
JOB_HANDLERS: dict[str, JobHandler] = {}


__all__ = [
    "BLOB_ROOT_ENV",
    "DATABASE_URL_ENV",
    "DEFAULT_BLOB_ROOT",
    "DEFAULT_DATABASE_URL",
    "DEFAULT_KEY_ROOT",
    "ENCRYPT_BLOBS_ENV",
    "JOB_HANDLERS",
    "KEY_ROOT_ENV",
    "blob_storage",
    "build_runtime",
    "database_url",
    "engine",
]
