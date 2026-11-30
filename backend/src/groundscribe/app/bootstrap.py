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

from sqlalchemy.engine import Engine, make_url

from groundscribe.accounts.context import utc_now
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.settings import AccountSettings
from groundscribe.app.runtime import Runtime
from groundscribe.checking.job import check_claims
from groundscribe.checking.request import CHECK_CLAIMS
from groundscribe.claims.staleness import EvidenceWatcher
from groundscribe.db import create_engine
from groundscribe.drafting.brief import DRAFT_ARTICLE
from groundscribe.drafting.job import draft_article
from groundscribe.editing.job import propose_edits
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.worker import FailureHook, JobContext, JobHandler, JobOutcome
from groundscribe.paths import BLOBS_DIRNAME, DATABASE_FILENAME, KEYS_DIRNAME, data_dir, local_path
from groundscribe.privacy.encryption import (
    BLOBS_KEY_NAME,
    SECRETS_KEY_NAME,
    EncryptedBlobStore,
    KeyFileStore,
    SecretBox,
)
from groundscribe.prompts import PromptStore, prompts_root
from groundscribe.reviewing.job import review_article
from groundscribe.reviewing.request import REVIEW_ARTICLE
from groundscribe.revising.job import revise_article
from groundscribe.revising.waiting import REVISE_ARTICLE
from groundscribe.sources.extraction_job import EXTRACT_SOURCE, extract_source, fail_extraction
from groundscribe.storage.blob_store import BlobStorage, BlobStore

#: Where the database lives, if not in the data directory.
DATABASE_URL_ENV = "GROUNDSCRIBE_DATABASE_URL"

#: The database password, given apart from the URL. A password inside a URL
#: has to be percent-encoded, and one that is not (``@``, ``/``, ``#``) silently
#: becomes a different host or database. Given here it is used as it is.
DATABASE_PASSWORD_ENV = "GROUNDSCRIBE_DATABASE_PASSWORD"

#: Where content-addressed artefact bytes are written, if not in the data directory.
BLOB_ROOT_ENV = "GROUNDSCRIBE_BLOB_ROOT"

#: Where encryption keys live, if not in ``keys/`` inside the data directory.
#: The default keeps them next to the data so nothing has to be configured;
#: pointing this elsewhere is what keeps a copy of the data directory from
#: carrying the keys that decrypt it.
KEY_ROOT_ENV = "GROUNDSCRIBE_KEY_ROOT"

#: Set to turn on encryption at rest for stored artefact content.
#:
#: Off by default, deliberately: switching it on for an installation that
#: already has blobs would make every one of them unreadable.
ENCRYPT_BLOBS_ENV = "GROUNDSCRIBE_ENCRYPT_BLOBS"

_SQLITE_FILE_PREFIX = "sqlite+pysqlite:///"


def _setting(name: str) -> str | None:
    """An environment setting, with whitespace treated as unset."""
    return os.environ.get(name, "").strip() or None


def _root(name: str, dirname: str) -> Path:
    """A storage root: where its own setting says, else inside the data directory."""
    configured = _setting(name)
    return local_path(configured) if configured else data_dir() / dirname


def database_url() -> str:
    """The database this installation uses: a SQLite file in the data directory by default.

    A relative SQLite file is anchored to the checkout rather than to wherever
    the process was started, so the API, the worker and a migration all open the
    same file.
    """
    url = _setting(DATABASE_URL_ENV)
    if url is None:
        return f"{_SQLITE_FILE_PREFIX}{data_dir() / DATABASE_FILENAME}"
    location = url.removeprefix(_SQLITE_FILE_PREFIX)
    if location == url:
        return _with_password(url)
    if not location or location.startswith(("/", ":memory:")):
        return url
    return f"{_SQLITE_FILE_PREFIX}{local_path(location)}"


def _with_password(url: str) -> str:
    """``url`` carrying the separately configured password, if there is one."""
    # Not ``_setting``: a password may begin or end with a space.
    password = os.environ.get(DATABASE_PASSWORD_ENV, "")
    if not password or make_url(url).get_backend_name() == "sqlite":
        return url
    return make_url(url).set(password=password).render_as_string(hide_password=False)


def blob_root() -> Path:
    """Where stored content is written."""
    return _root(BLOB_ROOT_ENV, BLOBS_DIRNAME)


def key_root() -> Path:
    """Where encryption keys are kept."""
    return _root(KEY_ROOT_ENV, KEYS_DIRNAME)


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
    keys = key_root()
    return Runtime(
        engine=engine(),
        blobs=blob_storage(blob_root(), keys),
        prompts=PromptStore(prompts_root()),
        secrets=SecretBox(KeyFileStore(keys, name=SECRETS_KEY_NAME)),
        clock=utc_now,
        passwords=Passwords(),
        account_settings=AccountSettings.from_env(),
    )


async def _extract_source(context: JobContext) -> JobOutcome:
    """Reading a source, against this process's storage, with its claims told of the result."""
    runtime = build_runtime()
    return await extract_source(
        context, blobs=runtime.blobs, clock=runtime.clock, watcher=EvidenceWatcher(runtime.clock)
    )


async def _check_claims(context: JobContext) -> JobOutcome:
    """Checking claims, against this process's storage and the owner's saved connection."""
    return await check_claims(context, runtime=build_runtime())


async def _draft_article(context: JobContext) -> JobOutcome:
    """Drafting an article, against this process's storage and the owner's saved connection."""
    return await draft_article(context, runtime=build_runtime())


async def _revise_article(context: JobContext) -> JobOutcome:
    """Revising the article, against this process's storage and the owner's saved connection."""
    return await revise_article(context, runtime=build_runtime())


async def _review_article(context: JobContext) -> JobOutcome:
    """Reviewing the article, against this process's storage and the owner's saved connection."""
    return await review_article(context, runtime=build_runtime())


async def _propose_edits(context: JobContext) -> JobOutcome:
    """Proposing edits, against this process's storage and the owner's saved connection."""
    return await propose_edits(context, runtime=build_runtime())


#: Every kind of job this application can run, by name.
#:
#: The one place a handler is registered: a kind that is enqueued but missing
#: here fails loudly when a worker claims it.
JOB_HANDLERS: dict[str, JobHandler] = {
    EXTRACT_SOURCE: _extract_source,
    CHECK_CLAIMS: _check_claims,
    DRAFT_ARTICLE: _draft_article,
    PROPOSE_EDITS: _propose_edits,
    REVISE_ARTICLE: _revise_article,
    REVIEW_ARTICLE: _review_article,
}

#: What to do when a job of a kind has failed for good, by name.
JOB_FAILURE_HOOKS: dict[str, FailureHook] = {EXTRACT_SOURCE: fail_extraction}


__all__ = [
    "BLOB_ROOT_ENV",
    "DATABASE_PASSWORD_ENV",
    "DATABASE_URL_ENV",
    "ENCRYPT_BLOBS_ENV",
    "JOB_FAILURE_HOOKS",
    "JOB_HANDLERS",
    "KEY_ROOT_ENV",
    "blob_root",
    "blob_storage",
    "build_runtime",
    "database_url",
    "engine",
    "key_root",
]
