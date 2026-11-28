"""What the job tests share: a controllable clock and predictable ids."""

from __future__ import annotations

import itertools
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from groundscribe.db import TransactionFactory, session_factory, transaction
from groundscribe.jobs.queue import JobQueue

START = datetime(2026, 3, 4, 12, 0, 0, tzinfo=UTC)


class Clock:
    """A clock that moves only when told to, a second at a time otherwise."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        self.now += timedelta(seconds=1)
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


def id_factory(prefix: str = "id") -> Callable[[], str]:
    counter = itertools.count(1)
    return lambda: f"{prefix}-{next(counter)}"


def transactions(engine: Engine) -> TransactionFactory:
    """Short committed transactions on ``engine``: what a runtime hands a worker."""
    factory = session_factory(engine)
    return lambda: transaction(factory)


def make_queue(session: Session, clock: Clock | None = None) -> JobQueue:
    return JobQueue(session, clock=clock or Clock(), id_factory=id_factory("job"))
