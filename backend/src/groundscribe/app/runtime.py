"""What the application is built out of.

One object holding the collaborators every entry point needs, assembled once per
process. The HTTP API, the worker and the command line each build a runtime and
work through it, so they cannot disagree about where things are stored.

It holds an engine, not a session. Nothing here keeps a transaction open; a
caller asks for one, for as long as it has something to read or write.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.settings import AccountSettings
from groundscribe.db import read_only, session_factory, transaction
from groundscribe.llm.generation import StructuredGenerator
from groundscribe.privacy.encryption import SecretBox
from groundscribe.prompts import PromptStore
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.provenance.redaction import Redactor
from groundscribe.storage.blob_store import BlobStorage


@dataclass(frozen=True)
class Runtime:
    """Everything an entry point needs, and nothing it should construct itself."""

    engine: Engine
    blobs: BlobStorage
    prompts: PromptStore
    secrets: SecretBox
    clock: Clock
    passwords: Passwords
    account_settings: AccountSettings

    def transaction(self) -> AbstractContextManager[Session]:
        """One short unit of work: commits on a clean exit, rolls back on an error."""
        return transaction(session_factory(self.engine))

    def read_transaction(self) -> AbstractContextManager[Session]:
        """A unit of work that will not write.

        On SQLite it takes no write lock, so it proceeds while something else is
        writing; on PostgreSQL it changes nothing.
        """
        return transaction(session_factory(read_only(self.engine)))

    def recorder(self, *, redactor: Redactor | None = None) -> ProvenanceRecorder:
        """A provenance recorder writing through this runtime.

        ``redactor`` is how a caller holding a credential no pattern would
        recognise — a model connection's key — keeps it out of what is stored.
        """
        return ProvenanceRecorder(self.transaction, self.blobs, redactor=redactor)

    def generator(self, *, redactor: Redactor | None = None) -> StructuredGenerator:
        """A generator that renders this runtime's prompts and records through it."""
        return StructuredGenerator(recorder=self.recorder(redactor=redactor), prompts=self.prompts)


#: How an application gets its runtime: a real deployment hands over the process-wide
#: one, a test the one bound to its own database.
RuntimeFactory = Callable[[], Runtime]

__all__ = ["Runtime", "RuntimeFactory"]
