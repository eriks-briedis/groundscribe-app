"""The ``groundscribe`` command: run the worker, migrate, export the contract, recover accounts."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from alembic import command
from alembic.config import Config

from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.errors import AccountError, NotFound
from groundscribe.accounts.management import COMMAND_LINE, AccountManager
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
users_app = typer.Typer(
    help="Inspect and recover accounts from the server's shell.", no_args_is_help=True
)
app.add_typer(worker_app, name="worker")
app.add_typer(contracts_app, name="contracts")
app.add_typer(db_app, name="db")
app.add_typer(users_app, name="users")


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


@users_app.command("list")
def users_list() -> None:
    """Print every account: sign-in name, role and status."""
    runtime = build_runtime()
    with runtime.read_transaction() as session:
        for user in UserDirectory(session, clock=runtime.clock).all():
            typer.echo(f"{user.login}\t{user.role.value}\t{user.status.value}")


@users_app.command("reset")
def users_reset(
    login: Annotated[str, typer.Argument(help="Sign-in name of the account to recover.")],
) -> None:
    """Print a one-time link for setting a new password, and end the account's sessions.

    The way back in when no administrator can sign in. It needs a shell on the
    server, which is the proof of authority.
    """
    configure_logging()
    runtime = build_runtime()
    try:
        with runtime.transaction() as session:
            user = UserDirectory(session, clock=runtime.clock).by_login(login.strip().lower())
            if user is None:
                raise NotFound(f"No account has the sign-in name {login!r}.")
            issued = AccountManager(
                session, settings=runtime.account_settings, clock=runtime.clock
            ).reset(user, actor_id=COMMAND_LINE)
    except AccountError as refusal:
        typer.echo(str(refusal), err=True)
        raise typer.Exit(code=1) from refusal
    typer.echo(f"/setup/{issued.token}")
    typer.echo(
        f"Open this path on the application's address to set a new password for {user.login}. "
        f"It works once and expires at {issued.expires_at.isoformat(timespec='minutes')}.",
        err=True,
    )


def run() -> None:
    """Console-script entry point."""
    app()


__all__ = ["app", "run"]
