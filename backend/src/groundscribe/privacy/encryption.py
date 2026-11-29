"""Encryption at rest: stored artefact content, and small secrets.

Two things are encrypted with keys kept under one root.

**Artefact content.** Everything recorded about a model call ends up as bytes in
the blob store, on a machine that gets backed up, synced and occasionally lent
out. :class:`EncryptedBlobStore` wraps the blob store so those bytes are
ciphertext on disk.

*Addressing stays on the plaintext.* A blob's content hash is the hash of what
it *is*. Two authentic encryptions of identical bytes differ — they must, or the
cipher would leak equality — so addressing on the ciphertext would end
deduplication and make every recorded content hash unverifiable, silently,
because the rows would still parse. So the wrapper hashes the plaintext, hands
:meth:`BlobStore.put_at` that address, and writes the ciphertext under it.

*The integrity check survives.* ``verify`` decrypts and re-hashes, so a blob
that stopped matching its record is still caught.

**Small secrets.** A credential a person typed in — the API key of a model
connection — is stored in a database column, and :class:`SecretBox` is what
makes that column ciphertext.

**Where the key lives.** :class:`KeyFileStore` keeps each named key in a file
of its own, 0600, under the key root. By default the key root is ``keys/``
inside the data directory, beside the database and the blobs, so that an
installation works with nothing configured. That protects a copy of the
database or of the blob root taken on its own; it does not protect a copy of
the whole data directory, which carries the keys with it. Keeping the key root
somewhere else (``GROUNDSCRIBE_KEY_ROOT``), or supplying the keys through the
environment, is what makes a backup of the data unreadable without them, and
is recommended wherever backups leave the machine.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
import re
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from groundscribe.storage.blob_store import BlobRef, BlobStore, content_hash

#: The name of the key that encrypts stored artefact content.
BLOBS_KEY_NAME = "blobs"

#: The name of the key that encrypts small secrets held in the database.
SECRETS_KEY_NAME = "secrets"

_KEY_NAME = re.compile(r"[a-z][a-z0-9_]*\Z")

#: Keeps the key of :meth:`SecretBox.digest` from being the key that encrypts.
_DIGEST_KEY_PURPOSE = b"groundscribe digest key "


def key_env(name: str) -> str:
    """The environment variable that supplies the key called ``name``.

    An environment variable is the one handover every launcher can perform — a
    shell profile, a systemd unit, a container secret mounted into the
    environment — so every named key has one.
    """
    return f"GROUNDSCRIBE_{name.upper()}_KEY"


class MissingKey(Exception):
    """These bytes were not encrypted with a key this process holds.

    Raised rather than returning whatever the cipher produced. A record full of
    unverifiable content is worse than an error, because it still looks
    complete.
    """


class KeyFileStore:
    """One named encryption key, in a file of its own.

    A file ``<name>.key`` under the key root, created 0600 inside a 0700
    directory, generated once on first use. Generated *once* because a key
    regenerated per process would make yesterday's data unreadable — the failure
    would look exactly like corruption and arrive a day after the cause.

    **Rotation.** The file, or the environment variable, may hold several keys:
    one per line, or separated by commas. The first encrypts; every one of them
    decrypts. Rotating is therefore putting a new key first and leaving the old
    one behind it until nothing encrypted under it remains.
    """

    def __init__(self, root: Path | str, *, name: str) -> None:
        if not _KEY_NAME.match(name):
            raise ValueError(f"{name!r} is not a key name: lower-case letters, digits, underscores")
        self._root = Path(root)
        self.name = name
        #: The variable that supplies this key instead of the file.
        self.env = key_env(name)
        #: Public so a person can find, back up, or rotate the key. A secret
        #: store nobody can locate is a secret store nobody can rotate.
        self.path = self._root / f"{name}.key"

    def keys(self) -> tuple[bytes, ...]:
        """Every key held, newest first: from the environment if supplied, else disk.

        The environment wins, and is never copied to the file. A deployment that
        supplies a key and also has a stale file beside the checkout must run
        with what it was given — a file that could silently take precedence
        makes "which key is this process using?" unanswerable, and the symptom
        is not an error but data that cannot be read back. Writing a supplied
        key down would also create a second, unmanaged copy that outlives
        rotation and that nobody knows to delete.
        """
        supplied = _split(os.environ.get(self.env, ""))
        if supplied:
            return supplied
        if self.path.exists():
            return self._stored()
        return self._generate()

    def fernet(self) -> MultiFernet:
        """A cipher that encrypts with the first key and decrypts with any of them."""
        return MultiFernet([Fernet(key) for key in self.keys()])

    def _stored(self) -> tuple[bytes, ...]:
        """The keys in the file; a file holding none is an error, not a prompt to overwrite it."""
        stored = _split(self.path.read_text(encoding="utf-8"))
        if not stored:
            raise MissingKey(f"{self.path} exists but holds no key")
        return stored

    def _generate(self) -> tuple[bytes, ...]:
        """Write a new key, readable only by its owner, unless one appeared meanwhile.

        The key is written to a temporary file and then linked to its name, so
        the name never exists without its content: a process that starts at
        the same moment either finds no file or reads a whole key.
        """
        self._root.mkdir(parents=True, exist_ok=True, mode=0o700)
        key = Fernet.generate_key()
        # Created 0600 from the start (``mkstemp`` does) rather than chmod'ed
        # after: between the two calls the key would be readable by others.
        descriptor, temporary = tempfile.mkstemp(
            dir=self._root, prefix=f".{self.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(key)
                handle.flush()
                os.fsync(handle.fileno())
            with contextlib.suppress(FileExistsError):
                # A link, not a rename: it refuses to replace a key another
                # process — the API and a worker start together — wrote first.
                # Theirs is the key; a second one written over it would orphan
                # whatever they have already encrypted.
                os.link(temporary, self.path)
        finally:
            os.unlink(temporary)
        return self._stored()


def _split(raw: str) -> tuple[bytes, ...]:
    """The keys in a file's or a variable's text: one per line or comma."""
    return tuple(part.encode("utf-8") for part in re.split(r"[\s,]+", raw) if part)


class SecretBox:
    """Encrypts small secrets — an API key — for storage in a database column.

    Text in, text out: the token is URL-safe base64, so it goes in an ordinary
    string column. The key is read once, when the box is built.
    """

    def __init__(self, keys: KeyFileStore) -> None:
        self._fernet = keys.fernet()
        self._digest_key = hashlib.sha256(_DIGEST_KEY_PURPOSE + keys.keys()[0]).digest()

    def digest(self, text: str) -> str:
        """A keyed digest of ``text``: the same text always gives the same one.

        For what has to be looked up again but must not be kept as written, such
        as a name somebody typed, which may be their password. Without the key a
        digest cannot be checked against guesses, as an unkeyed one can.
        """
        return hmac.new(self._digest_key, text.encode("utf-8"), hashlib.sha256).hexdigest()

    def encrypt(self, secret: str) -> str:
        """The token to store in place of ``secret``."""
        return self._fernet.encrypt(secret.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str) -> str:
        """The secret behind a stored token; :class:`MissingKey` if it cannot be read."""
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, UnicodeError) as error:
            raise MissingKey(
                "this secret was not encrypted with a key this process holds "
                "(or it has been altered); refusing to guess at its content"
            ) from error


class EncryptedBlobStore:
    """A blob store whose bytes on disk are ciphertext.

    Wraps rather than replaces :class:`BlobStore`: write-once semantics, the
    atomic rename and the directory fan-out are all properties of the store
    underneath, and a second implementation of them would be a second set of
    bugs.
    """

    def __init__(self, blobs: BlobStore, keys: KeyFileStore) -> None:
        self._blobs = blobs
        self._fernet = keys.fernet()

    def put(self, content: bytes) -> BlobRef:
        """Encrypt ``content`` and store it under the address of the plaintext."""
        return self._blobs.put_at(content_hash(content), self._fernet.encrypt(content))

    def get(self, digest: str) -> bytes:
        """Return the plaintext stored under ``digest``.

        ``KeyError`` if it is not there, :class:`MissingKey` if it is there and
        this process cannot read it. The two are different problems and a caller
        that could not tell them apart would go looking in the wrong place.
        """
        try:
            return self._fernet.decrypt(self._blobs.get(digest))
        except InvalidToken as error:
            raise MissingKey(
                f"blob {digest} was not encrypted with a key this process holds "
                f"(or its bytes have been altered); refusing to guess at its content"
            ) from error

    def verify(self, digest: str) -> bool:
        """True iff the stored bytes still decrypt to something hashing to ``digest``.

        One check covering two failures — a tampered blob and a swapped one —
        because from the record's point of view they are the same failure: the
        content is not what the record says it is.
        """
        try:
            return content_hash(self.get(digest)) == digest
        except (KeyError, MissingKey):
            return False


__all__ = [
    "BLOBS_KEY_NAME",
    "SECRETS_KEY_NAME",
    "EncryptedBlobStore",
    "KeyFileStore",
    "MissingKey",
    "SecretBox",
    "key_env",
]
