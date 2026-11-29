"""A user's connection and their recent test results, in the database.

Bound to a session; never commits. Nothing here contacts an endpoint.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Final

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.connections.errors import (
    KeyUnreadable,
    NoModelConnection,
    NothingToKeep,
    TooManyTests,
)
from groundscribe.connections.fingerprint import fingerprint
from groundscribe.connections.models import ConnectionTest, ModelConnection
from groundscribe.connections.settings_form import Endpoint
from groundscribe.llm.connection_test import ConnectionReport
from groundscribe.llm.enums import StructuredOutputMode
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.privacy.encryption import MissingKey, SecretBox

#: How long a test result can be attached to saved settings, and how long it is kept.
TEST_LIFETIME: Final = timedelta(hours=1)

#: Tests a user may start within :data:`TEST_WINDOW`. Each one makes real model calls.
TESTS_PER_WINDOW: Final = 6
TEST_WINDOW: Final = timedelta(minutes=1)

_log = event_logger(__name__)


@dataclass(frozen=True)
class _Findings:
    """What a test found, as stored on the connection."""

    structured_output_mode: StructuredOutputMode | None
    streaming: bool | None
    tested_at: datetime | None
    report: dict[str, Any] | None


_UNTESTED = _Findings(None, None, None, None)


class ConnectionStore:
    """The signed-in user's connection, as its owner sees it."""

    def __init__(self, session: Session, *, secrets: SecretBox, clock: Clock) -> None:
        self._session = session
        self._secrets = secrets
        self._clock = clock

    def current(self, user_id: str) -> ModelConnection | None:
        return self._session.scalars(
            select(ModelConnection).where(ModelConnection.user_id == user_id)
        ).one_or_none()

    def required(self, user_id: str) -> ModelConnection:
        connection = self.current(user_id)
        if connection is None:
            raise NoModelConnection()
        return connection

    def key_of(self, connection: ModelConnection) -> str:
        """The stored key, decrypted; ``""`` for a connection that has none.

        Raises :class:`~groundscribe.connections.errors.KeyUnreadable` for one
        this installation can no longer decrypt.
        """
        if connection.api_key_encrypted is None:
            return ""
        try:
            return self._secrets.decrypt(connection.api_key_encrypted)
        except MissingKey:
            raise KeyUnreadable() from None

    def endpoint_of(self, connection: ModelConnection) -> Endpoint:
        return Endpoint(
            api_type=connection.api_type,
            base_url=connection.base_url,
            model=connection.model,
            api_key=self.key_of(connection),
        )

    def with_key(self, user_id: str, endpoint: Endpoint, *, keep: bool) -> Endpoint:
        """``endpoint`` carrying the key to use: the one typed, else the stored one if asked.

        A key typed wins over ``keep``. Neither leaves the endpoint without one.
        """
        if endpoint.api_key or not keep:
            return endpoint
        connection = self.current(user_id)
        if connection is None:
            raise NothingToKeep()
        return replace(endpoint, api_key=self.key_of(connection))

    def save(
        self, user_id: str, *, name: str, endpoint: Endpoint, test_id: str | None
    ) -> ModelConnection:
        """Create or replace the user's connection.

        What a test found stays only if it was found for these very settings:
        the test ``test_id`` names, or else the earlier save's.
        """
        now = self._clock()
        connection = self.current(user_id)
        findings = self._findings(user_id, endpoint, test_id, connection, now)
        if connection is None:
            connection = ModelConnection(id=uuid.uuid4().hex, user_id=user_id, created_at=now)
            self._session.add(connection)
        connection.name = name
        connection.api_type = endpoint.api_type
        connection.base_url = endpoint.base_url
        connection.model = endpoint.model
        connection.api_key_encrypted = (
            self._secrets.encrypt(endpoint.api_key) if endpoint.api_key else None
        )
        connection.structured_output_mode = findings.structured_output_mode
        connection.streaming = findings.streaming
        connection.tested_at = findings.tested_at
        connection.test_report = findings.report
        connection.updated_at = now
        self._session.flush()
        _log.info(
            "connection.saved", Correlation(user_id=user_id), tested=findings.report is not None
        )
        return connection

    def _findings(
        self,
        user_id: str,
        endpoint: Endpoint,
        test_id: str | None,
        connection: ModelConnection | None,
        now: datetime,
    ) -> _Findings:
        wanted = fingerprint(endpoint)
        test = None if test_id is None else self._session.get(ConnectionTest, test_id)
        if (
            test is not None
            and test.user_id == user_id
            and now - test.created_at < TEST_LIFETIME
            and test.fingerprint == wanted
        ):
            return _Findings(
                test.structured_output_mode, test.streaming, test.created_at, test.report
            )
        if connection is not None and self._unchanged(connection, wanted):
            return _Findings(
                connection.structured_output_mode,
                connection.streaming,
                connection.tested_at,
                connection.test_report,
            )
        return _UNTESTED

    def _unchanged(self, connection: ModelConnection, wanted: str) -> bool:
        try:
            return fingerprint(self.endpoint_of(connection)) == wanted
        except KeyUnreadable:
            # A key this installation can no longer read is being replaced, which
            # is how a person gets out of that state; nothing is known to match.
            return False

    def delete(self, user_id: str) -> None:
        """Remove the connection and the user's test results. Nothing to remove is not an error."""
        self._session.execute(delete(ModelConnection).where(ModelConnection.user_id == user_id))
        self._session.execute(delete(ConnectionTest).where(ConnectionTest.user_id == user_id))
        _log.info("connection.deleted", Correlation(user_id=user_id))

    def refuse_if_testing_too_often(self, user_id: str) -> None:
        """Raise :class:`TooManyTests` if the user started their share of tests this minute."""
        now = self._clock()
        started = list(
            self._session.scalars(
                select(ConnectionTest.created_at)
                .where(
                    ConnectionTest.user_id == user_id, ConnectionTest.created_at > now - TEST_WINDOW
                )
                .order_by(ConnectionTest.created_at)
            )
        )
        if len(started) >= TESTS_PER_WINDOW:
            wait = started[len(started) - TESTS_PER_WINDOW] + TEST_WINDOW - now
            raise TooManyTests(timedelta(seconds=max(1, math.ceil(wait.total_seconds()))))

    def record_test(
        self, user_id: str, endpoint: Endpoint, report: ConnectionReport
    ) -> ConnectionTest:
        """Keep what a test found, and drop the user's results that are too old to attach."""
        now = self._clock()
        self._session.execute(
            delete(ConnectionTest).where(
                ConnectionTest.user_id == user_id, ConnectionTest.created_at <= now - TEST_LIFETIME
            )
        )
        test = ConnectionTest(
            id=uuid.uuid4().hex,
            user_id=user_id,
            fingerprint=fingerprint(endpoint),
            # The model list is for the form's picker. It is not a finding about
            # these settings, and it can be long.
            report=report.model_dump(mode="json", exclude={"model_ids"}),
            structured_output_mode=report.structured_output_mode,
            streaming=report.streaming,
            created_at=now,
        )
        self._session.add(test)
        self._session.flush()
        _log.info("connection.tested", Correlation(user_id=user_id), usable=report.usable)
        return test


__all__ = ["TESTS_PER_WINDOW", "TEST_LIFETIME", "TEST_WINDOW", "ConnectionStore"]
