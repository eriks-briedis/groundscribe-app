"""Staging: what is removed when it expires, and what two requests removing it at once do."""

from __future__ import annotations

import warnings
from typing import Any

import pytest
from sqlalchemy import delete, func, select

from account_helpers import SteppedClock, add_user
from groundscribe.app.runtime import Runtime
from groundscribe.importing.limits import UPLOAD_LIFETIME
from groundscribe.importing.models import StagedUpload
from groundscribe.importing.staging import Staging


def test_a_purge_that_finds_its_rows_already_removed_by_another_request_says_nothing(
    runtime: Runtime, clock: SteppedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two requests purge at once, read the same expired rows, and the second deletes what the
    first already has: with the objects deleted one by one that is a warning of the ORM's."""
    with runtime.transaction() as session:
        add_user(session, "u1")
        Staging(session, runtime.blobs, clock=clock).stage_upload(
            "u1", file_name="a.md", data=b"Waiting."
        )
    clock.advance(seconds=UPLOAD_LIFETIME.total_seconds() + 1)
    removed = Staging._remove

    def removed_by_the_other_request_first(self: Staging, **given: Any) -> None:
        self._session.execute(delete(StagedUpload))
        removed(self, **given)

    monkeypatch.setattr(Staging, "_remove", removed_by_the_other_request_first)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with runtime.transaction() as session:
            Staging(session, runtime.blobs, clock=clock).purge_expired()

    with runtime.read_transaction() as session:
        assert session.scalar(select(func.count()).select_from(StagedUpload)) == 0


def test_a_purge_removes_a_batch_of_expired_rows_and_leaves_the_rest(
    runtime: Runtime, clock: SteppedClock
) -> None:
    with runtime.transaction() as session:
        add_user(session, "u1")
        staging = Staging(session, runtime.blobs, clock=clock)
        staging.stage_upload("u1", file_name="old.md", data=b"Old.")
        clock.advance(hours=23)
        staging.stage_upload("u1", file_name="newer.md", data=b"Newer.")
    clock.advance(hours=1, minutes=1)

    with runtime.transaction() as session:
        Staging(session, runtime.blobs, clock=clock).purge_expired()

    with runtime.read_transaction() as session:
        assert [upload.file_name for upload in session.scalars(select(StagedUpload))] == [
            "newer.md"
        ]
