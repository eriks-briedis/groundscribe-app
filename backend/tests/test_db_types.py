"""``UTCDateTime``: the same aware instant in and out, whatever the backend does."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import Column, MetaData, String, Table, insert, select
from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect
from sqlalchemy.engine import Dialect, make_url
from sqlalchemy.exc import StatementError
from sqlalchemy.schema import CreateTable

from groundscribe.db import UTCDateTime, create_engine

_metadata = MetaData()
_stamps = Table(
    "stamp_probe",
    _metadata,
    Column("id", String, primary_key=True),
    Column("at", UTCDateTime, nullable=True),
)


def _postgresql() -> Dialect:
    return make_url("postgresql+psycopg://").get_dialect()()


def _round_trip(value: datetime | None) -> datetime | None:
    engine = create_engine()
    _metadata.create_all(engine)
    try:
        with engine.begin() as conn:
            conn.execute(insert(_stamps).values(id="probe", at=value))
            loaded: datetime | None = conn.execute(select(_stamps.c.at)).scalar_one()
            return loaded
    finally:
        engine.dispose()


def test_utc_datetime_round_trips_aware_and_stays_aware() -> None:
    moment = datetime(2026, 7, 25, 14, 30, 15, 123456, tzinfo=UTC)
    loaded = _round_trip(moment)
    assert loaded == moment
    assert loaded is not None and loaded.utcoffset() == timedelta(0)


def test_non_utc_input_is_normalised_to_the_same_instant_in_utc() -> None:
    moment = datetime(2026, 7, 25, 16, 30, tzinfo=timezone(timedelta(hours=2)))
    assert _round_trip(moment) == datetime(2026, 7, 25, 14, 30, tzinfo=UTC)


def test_naive_datetimes_are_rejected_rather_than_guessed() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        UTCDateTime().process_bind_param(datetime(2026, 7, 25, 14, 30), sqlite_dialect())


def test_naive_datetimes_are_rejected_on_the_way_into_the_database() -> None:
    with pytest.raises(StatementError, match="timezone-aware"):
        _round_trip(datetime(2026, 7, 25, 14, 30))


def test_null_timestamps_round_trip() -> None:
    assert _round_trip(None) is None


def test_postgresql_stores_the_instant_with_its_zone() -> None:
    """Without a zone, PostgreSQL converts each value to the server's own time zone."""
    ddl = str(CreateTable(_stamps).compile(dialect=_postgresql()))

    assert "at TIMESTAMP WITH TIME ZONE" in ddl


def test_a_value_read_in_another_zone_comes_back_as_utc() -> None:
    read = datetime(2026, 7, 25, 16, 30, tzinfo=timezone(timedelta(hours=2)))

    loaded = UTCDateTime().process_result_value(read, _postgresql())

    assert loaded == read
    assert loaded is not None and loaded.utcoffset() == timedelta(0)
