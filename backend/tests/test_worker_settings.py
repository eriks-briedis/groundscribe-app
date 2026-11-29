"""How many jobs a worker runs at once: an installation's setting, read the same way everywhere."""

from __future__ import annotations

from typing import Any, ClassVar

import pytest
from fastapi import FastAPI
from typer.testing import CliRunner

from groundscribe.api import asgi
from groundscribe.cli import main
from groundscribe.jobs.settings import DEFAULT_WORKER_JOBS, WORKER_JOBS_ENV, worker_jobs
from groundscribe.jobs.worker import Worker

runner = CliRunner()


def test_a_worker_runs_four_jobs_at_once_unless_told_otherwise() -> None:
    assert DEFAULT_WORKER_JOBS == 4
    assert worker_jobs({}) == 4
    assert worker_jobs({WORKER_JOBS_ENV: "  "}) == 4


@pytest.mark.parametrize(("value", "jobs"), [("1", 1), ("2", 2), (" 8 ", 8), ("16", 16)])
def test_the_setting_names_how_many(value: str, jobs: int) -> None:
    assert worker_jobs({WORKER_JOBS_ENV: value}) == jobs


@pytest.mark.parametrize("value", ["0", "-1", "many", "2.5", "1e3"])
def test_a_setting_below_one_or_not_a_number_is_refused_not_ignored(value: str) -> None:
    with pytest.raises(ValueError, match=f"{WORKER_JOBS_ENV} must be a whole number of at least 1"):
        worker_jobs({WORKER_JOBS_ENV: value})


def test_the_environment_is_what_is_read_when_none_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(WORKER_JOBS_ENV, "3")

    assert worker_jobs() == 3


class _Spy(Worker):
    """A worker that notes how many jobs it was told to run at once."""

    built: ClassVar[list[int]] = []

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.built.append(kwargs["concurrency"])


def test_the_command_line_worker_runs_as_many_jobs_as_the_setting_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Spy.built.clear()

    async def stop_immediately(self: Worker, *, poll_seconds: float) -> None:
        return None

    monkeypatch.setattr(main, "Worker", _Spy)
    monkeypatch.setattr(main, "_use_existing_data", lambda directory: None)
    monkeypatch.setattr(Worker, "run_forever", stop_immediately)
    monkeypatch.setenv(WORKER_JOBS_ENV, "3")

    result = runner.invoke(main.app, ["worker", "run"])

    assert result.exit_code == 0, result.output
    assert _Spy.built == [3]


def test_the_worker_inside_the_server_runs_as_many_jobs_as_the_setting_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Spy.built.clear()
    monkeypatch.setattr(asgi, "Worker", _Spy)
    monkeypatch.setattr(asgi, "served_app", lambda: FastAPI())
    monkeypatch.setattr(asgi, "web_root", lambda: None)
    monkeypatch.setenv(WORKER_JOBS_ENV, "2")

    asgi.served_site()
    asgi.served_site(with_worker=False)

    assert _Spy.built == [2]
