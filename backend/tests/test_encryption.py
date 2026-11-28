"""Encryption at rest: blobs, small secrets, and where the keys are kept."""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet

from groundscribe.app.bootstrap import ENCRYPT_BLOBS_ENV, blob_storage
from groundscribe.privacy.encryption import (
    BLOBS_KEY_NAME,
    SECRETS_KEY_NAME,
    EncryptedBlobStore,
    KeyFileStore,
    MissingKey,
    SecretBox,
    key_env,
)
from groundscribe.storage.blob_store import BlobStore, content_hash

CONTENT = b"The unreleased figures: revenue fell 12% in the third quarter."
API_KEY = "sk-test-0123456789abcdef"


@pytest.fixture
def blob_root(tmp_path: Path) -> Path:
    return tmp_path / "blobs"


@pytest.fixture
def key_root(tmp_path: Path) -> Path:
    return tmp_path / "keys"


@pytest.fixture
def keys(key_root: Path) -> KeyFileStore:
    return KeyFileStore(key_root, name=BLOBS_KEY_NAME)


@pytest.fixture
def store(blob_root: Path, keys: KeyFileStore) -> EncryptedBlobStore:
    return EncryptedBlobStore(BlobStore(blob_root), keys)


def _files(root: Path) -> list[Path]:
    return [path for path in root.rglob("*") if path.is_file()]


# ---------------------------------------------------------------- encrypted blobs


def test_the_stored_bytes_are_not_the_content(store: EncryptedBlobStore, blob_root: Path) -> None:
    store.put(CONTENT)

    (blob,) = _files(blob_root)
    assert b"revenue" not in blob.read_bytes()


def test_what_goes_in_comes_back_out(store: EncryptedBlobStore) -> None:
    ref = store.put(CONTENT)
    assert store.get(ref.content_hash) == CONTENT


def test_the_address_is_still_the_hash_of_the_plaintext(store: EncryptedBlobStore) -> None:
    assert store.put(CONTENT).content_hash == content_hash(CONTENT)


def test_identical_content_still_dedups(store: EncryptedBlobStore, blob_root: Path) -> None:
    store.put(CONTENT)
    store.put(CONTENT)
    assert len(_files(blob_root)) == 1


def test_tampering_is_still_detected(store: EncryptedBlobStore, blob_root: Path) -> None:
    ref = store.put(CONTENT)
    assert store.verify(ref.content_hash) is True

    (blob,) = _files(blob_root)
    blob.write_bytes(blob.read_bytes()[:-4] + b"AAAA")

    assert store.verify(ref.content_hash) is False


def test_a_missing_blob_is_still_a_missing_blob(store: EncryptedBlobStore) -> None:
    with pytest.raises(KeyError):
        store.get("0" * 64)
    assert store.verify("0" * 64) is False


def test_a_second_store_over_the_same_key_can_read_the_first(
    store: EncryptedBlobStore, blob_root: Path, keys: KeyFileStore
) -> None:
    ref = store.put(CONTENT)
    assert EncryptedBlobStore(BlobStore(blob_root), keys).get(ref.content_hash) == CONTENT


def test_a_store_with_the_wrong_key_refuses_rather_than_guesses(
    store: EncryptedBlobStore, blob_root: Path, tmp_path: Path
) -> None:
    ref = store.put(CONTENT)
    stranger = EncryptedBlobStore(
        BlobStore(blob_root), KeyFileStore(tmp_path / "other", name=BLOBS_KEY_NAME)
    )

    with pytest.raises(MissingKey):
        stranger.get(ref.content_hash)
    assert stranger.verify(ref.content_hash) is False


# ---------------------------------------------------------------- the key store


def test_the_key_is_generated_once_and_then_reused(keys: KeyFileStore) -> None:
    assert keys.keys() == keys.keys()
    assert keys.path.name == "blobs.key"


def test_the_key_file_is_not_readable_by_anyone_else(keys: KeyFileStore) -> None:
    keys.keys()
    assert keys.path.stat().st_mode & 0o777 == 0o600
    assert keys.path.parent.stat().st_mode & 0o777 == 0o700


def test_named_keys_are_separate_files_and_separate_keys(key_root: Path) -> None:
    blobs = KeyFileStore(key_root, name=BLOBS_KEY_NAME)
    secrets = KeyFileStore(key_root, name=SECRETS_KEY_NAME)

    assert blobs.keys() != secrets.keys()
    assert {path.name for path in _files(key_root)} == {"blobs.key", "secrets.key"}
    assert (blobs.env, secrets.env) == ("GROUNDSCRIBE_BLOBS_KEY", "GROUNDSCRIBE_SECRETS_KEY")


@pytest.mark.parametrize("name", ["", "Secrets", "../escape", "1st", "with space"])
def test_a_key_name_must_be_a_plain_identifier(key_root: Path, name: str) -> None:
    with pytest.raises(ValueError, match="key name"):
        KeyFileStore(key_root, name=name)


def test_a_supplied_key_is_used_and_never_written_to_disk(
    keys: KeyFileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    supplied = Fernet.generate_key()
    monkeypatch.setenv(key_env(BLOBS_KEY_NAME), supplied.decode())

    assert keys.keys() == (supplied,)
    assert not keys.path.exists()


def test_the_environment_wins_over_a_file_that_is_already_there(
    keys: KeyFileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    (on_disk,) = keys.keys()
    supplied = Fernet.generate_key()
    monkeypatch.setenv(key_env(BLOBS_KEY_NAME), supplied.decode())

    assert keys.keys() == (supplied,)
    assert keys.path.read_bytes() == on_disk


def test_a_key_another_process_generated_first_is_adopted(
    keys: KeyFileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs = Fernet.generate_key()
    real_exists = Path.exists

    def not_yet(path: Path) -> bool:
        return False if path == keys.path else real_exists(path)

    keys.path.parent.mkdir(parents=True)
    keys.path.write_bytes(theirs)
    monkeypatch.setattr(Path, "exists", not_yet)

    assert keys.keys() == (theirs,)


def test_a_key_file_never_exists_before_it_holds_its_key(
    keys: KeyFileStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second process that finds the file reads it at once."""
    real_fdopen = os.fdopen
    seen_before_the_write: list[bool] = []

    def watching(descriptor: int, *args: Any, **kwargs: Any) -> Any:
        seen_before_the_write.append(keys.path.exists())
        return real_fdopen(descriptor, *args, **kwargs)

    monkeypatch.setattr(os, "fdopen", watching)

    keys.keys()

    assert seen_before_the_write == [False]
    assert [path.name for path in keys.path.parent.iterdir()] == [keys.path.name]


def test_processes_starting_together_agree_on_one_key(key_root: Path) -> None:
    start = threading.Barrier(16)

    def first_use() -> tuple[bytes, ...]:
        start.wait(timeout=10)
        return KeyFileStore(key_root, name=SECRETS_KEY_NAME).keys()

    with ThreadPoolExecutor(max_workers=16) as pool:
        found = {future.result() for future in [pool.submit(first_use) for _ in range(16)]}

    assert len(found) == 1


def test_an_empty_key_file_is_an_error_rather_than_overwritten(keys: KeyFileStore) -> None:
    keys.path.parent.mkdir(parents=True)
    keys.path.write_text("\n", encoding="utf-8")

    with pytest.raises(MissingKey, match="holds no key"):
        keys.keys()
    assert keys.path.read_text(encoding="utf-8") == "\n"


# ---------------------------------------------------------------- the secret box


@pytest.fixture
def box(key_root: Path) -> SecretBox:
    return SecretBox(KeyFileStore(key_root, name=SECRETS_KEY_NAME))


def test_a_secret_round_trips_through_text(box: SecretBox) -> None:
    token = box.encrypt(API_KEY)

    assert isinstance(token, str)
    assert API_KEY not in token
    assert token.isascii()
    assert box.decrypt(token) == API_KEY


def test_the_same_secret_encrypts_differently_each_time(box: SecretBox) -> None:
    assert box.encrypt(API_KEY) != box.encrypt(API_KEY)


def test_non_ascii_secrets_survive(box: SecretBox) -> None:
    assert box.decrypt(box.encrypt("pässwörd-✓")) == "pässwörd-✓"


def test_a_second_box_over_the_same_key_root_reads_the_first(
    box: SecretBox, key_root: Path
) -> None:
    token = box.encrypt(API_KEY)
    assert SecretBox(KeyFileStore(key_root, name=SECRETS_KEY_NAME)).decrypt(token) == API_KEY


@pytest.mark.parametrize("token", ["", "not-a-token", "gAAAAAB-truncated", "tökén"])
def test_a_token_that_cannot_be_read_is_refused(box: SecretBox, token: str) -> None:
    with pytest.raises(MissingKey):
        box.decrypt(token)


def test_a_box_with_another_key_refuses_rather_than_guesses(box: SecretBox, tmp_path: Path) -> None:
    stranger = SecretBox(KeyFileStore(tmp_path / "other", name=SECRETS_KEY_NAME))

    with pytest.raises(MissingKey):
        stranger.decrypt(box.encrypt(API_KEY))


def test_rotation_encrypts_with_the_new_key_and_still_reads_the_old(
    key_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    env = key_env(SECRETS_KEY_NAME)
    keys = KeyFileStore(key_root, name=SECRETS_KEY_NAME)

    monkeypatch.setenv(env, old)
    under_old = SecretBox(keys).encrypt(API_KEY)

    monkeypatch.setenv(env, f"{new},{old}")
    rotated = SecretBox(keys)
    under_new = rotated.encrypt(API_KEY)

    assert rotated.decrypt(under_old) == API_KEY
    monkeypatch.setenv(env, new)
    only_new = SecretBox(keys)
    assert only_new.decrypt(under_new) == API_KEY
    with pytest.raises(MissingKey):
        only_new.decrypt(under_old)


def test_a_key_file_may_hold_several_keys_one_per_line(key_root: Path) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    keys = KeyFileStore(key_root, name=SECRETS_KEY_NAME)
    key_root.mkdir()
    keys.path.write_text(f"{old}\n", encoding="utf-8")
    under_old = SecretBox(keys).encrypt(API_KEY)

    keys.path.write_text(f"{new}\n{old}\n", encoding="utf-8")

    assert keys.keys() == (new.encode(), old.encode())
    assert SecretBox(keys).decrypt(under_old) == API_KEY


# ---------------------------------------------------------------- opting in


def test_blob_encryption_is_off_unless_a_deployment_asks(
    blob_root: Path, key_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ENCRYPT_BLOBS_ENV, raising=False)

    assert isinstance(blob_storage(blob_root, key_root), BlobStore)
    assert not key_root.exists()


def test_asking_for_blob_encryption_gets_it(
    blob_root: Path, key_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(ENCRYPT_BLOBS_ENV, "1")

    storage = blob_storage(blob_root, key_root)
    storage.put(CONTENT)

    assert isinstance(storage, EncryptedBlobStore)
    assert (key_root / "blobs.key").exists()
    assert not any("key" in path.name for path in _files(blob_root))
