"""The ``groundscribe`` command: run the worker, migrate, export the contract."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from alembic import command
from alembic.config import Config

from groundscribe.api.openapi import CONTRACT_PATH, contract_app, export_schema
from groundscribe.app.bootstrap import JOB_HANDLERS, build_runtime
from groundscribe.config import load_env_file
from groundscribe.jobs.worker import Worker
from groundscribe.observability.logging import configure_logging
from groundscribe.paths import repo_root

app = typer.Typer(help="GroundScribe administration.", no_args_is_help=True)
worker_app = typer.Typer(help="Run the background worker.", no_args_is_help=True)
contracts_app = typer.Typer(help="Generate the API contract.", no_args_is_help=True)
db_app = typer.Typer(help="Manage the database schema.", no_args_is_help=True)
app.add_typer(worker_app, name="worker")
app.add_typer(contracts_app, name="contracts")
app.add_typer(db_app, name="db")


@app.callback()
def main() -> None:
    """Load the machine's ``.env`` before any command reads its settings."""
    load_env_file()


@worker_app.command("run")
def worker_run(
    once: Annotated[
        bool, typer.Option("--once", help="Drain what is queued now, then exit.")
    ] = False,
    worker_id: Annotated[str, typer.Option(help="Name this worker reports itself as.")] = "worker",
    poll_seconds: Annotated[
        float, typer.Option(help="How long to wait before looking for work again.")
    ] = 1.0,
) -> None:
    """Run queued jobs until stopped, recovering any a previous worker abandoned."""
    configure_logging()
    worker = Worker(
        transaction=build_runtime().transaction, handlers=JOB_HANDLERS, worker_id=worker_id
    )
    if once:
        reclaimed = worker.recover()
        done = asyncio.run(worker.run_until_idle())
        typer.echo(f"reclaimed {len(reclaimed)} job(s), ran {len(done)} job(s)")
        return
    asyncio.run(worker.run_forever(poll_seconds=poll_seconds))


@contracts_app.command("export")
def contracts_export(
    path: Annotated[Path, typer.Option(help="Where to write the contract.")] = CONTRACT_PATH,
) -> None:
    """Write the OpenAPI contract the frontend's types are generated from."""
    typer.echo(f"wrote {export_schema(contract_app(), path=path)}")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Migrate the configured database to the latest schema."""
    command.upgrade(Config(str(repo_root() / "alembic.ini")), "head")


def run() -> None:
    """Console-script entry point."""
    app()


__all__ = ["app", "run"]
