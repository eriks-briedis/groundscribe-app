"""What the application creates under the data directory is closed to other users of the machine.

Checked under a umask that would let everybody in, so that a file is private
because the code made it so and not because of how the test was started.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from pathlib import Path

import pytest

from groundscribe.app import bootstrap
from groundscribe.db import create_engine
from groundscribe.paths import DATA_DIR_ENV, ensure_data_dir
from groundscribe.privacy.encryption import (
    BLOBS_KEY_NAME,
    SECRETS_KEY_NAME,
    KeyFileStore,
    SecretBox,
)
from groundscribe.storage.blob_store import BlobStore

pytestmark = pytest.mark.skipif(os.name != "posix", reason="owner-only modes are a POSIX rule")


@pytest.fixture(autouse=True)
def open_umask() -> Iterator[None]:
    before = os.umask(0)
    try:
        yield
    finally:
        os.umask(before)


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_data_directory_the_application_makes_is_for_its_owner_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))

    created = ensure_data_dir()

    assert _mode(created) == 0o700


@pytest.mark.parametrize("name", [SECRETS_KEY_NAME, BLOBS_KEY_NAME])
def test_a_key_is_made_in_a_private_file_in_a_private_directory(
    tmp_path: Path, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(KeyFileStore(tmp_path, name=name).env, raising=False)
    store = KeyFileStore(tmp_path / "keys", name=name)

    SecretBox(store)

    assert _mode(store.path.parent) == 0o700
    assert _mode(store.path) == 0o600
    assert [path.name for path in store.path.parent.iterdir()] == [f"{name}.key"]


def test_a_key_supplied_through_the_environment_is_never_written_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = KeyFileStore(tmp_path / "keys", name=SECRETS_KEY_NAME)
    monkeypatch.setenv(store.env, "UkZqSFZMZXNlbnRpbmVsLW5vdC1hLXJlYWwta2V5LTAwMDA=")

    store.keys()

    assert not (tmp_path / "keys").exists()


def test_the_database_the_application_makes_is_private_with_the_files_beside_it(
    tmp_path: Path,
) -> None:
    engine = create_engine(f"sqlite+pysqlite:///{tmp_path / 'data' / 'groundscribe.db'}")
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql("CREATE TABLE t (x INTEGER)")
            connection.exec_driver_sql("INSERT INTO t VALUES (1)")
            modes = {path.name: _mode(path) for path in (tmp_path / "data").iterdir()}
    finally:
        engine.dispose()

    assert modes == {
        "groundscribe.db": 0o600,
        "groundscribe.db-shm": 0o600,
        "groundscribe.db-wal": 0o600,
    }


def test_a_database_that_is_already_there_keeps_the_mode_it_has(tmp_path: Path) -> None:
    existing = tmp_path / "groundscribe.db"
    existing.touch(mode=0o640)
    existing.chmod(0o640)

    create_engine(f"sqlite+pysqlite:///{existing}").dispose()

    assert _mode(existing) == 0o640


def test_a_stored_blob_is_private(tmp_path: Path) -> None:
    store = BlobStore(tmp_path / "blobs")

    reference = store.put(b"what a writer wrote")

    assert _mode(tmp_path / "blobs" / reference.location) == 0o600


def test_a_whole_installation_is_private_where_it_holds_a_secret(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The three places together, made the way a first start makes them."""
    monkeypatch.setenv(DATA_DIR_ENV, str(tmp_path / "data"))
    monkeypatch.delenv(bootstrap.DATABASE_URL_ENV, raising=False)
    monkeypatch.delenv(bootstrap.KEY_ROOT_ENV, raising=False)
    monkeypatch.delenv(KeyFileStore(tmp_path, name=SECRETS_KEY_NAME).env, raising=False)
    bootstrap.engine.cache_clear()
    bootstrap.build_runtime.cache_clear()
    try:
        ensure_data_dir()
        runtime = bootstrap.build_runtime()
        with runtime.transaction() as session:
            session.connection().exec_driver_sql("SELECT 1")
        data = tmp_path / "data"
        assert _mode(data) == 0o700
        assert _mode(data / "keys") == 0o700
        assert _mode(data / "keys" / "secrets.key") == 0o600
        assert _mode(data / "groundscribe.db") == 0o600
    finally:
        bootstrap.engine().dispose()
        bootstrap.engine.cache_clear()
        bootstrap.build_runtime.cache_clear()
