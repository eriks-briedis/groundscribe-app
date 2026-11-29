"""The ``groundscribe`` command: serve, run jobs, migrate, export the contract, recover accounts."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Annotated

import typer
import uvicorn

from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.errors import AccountError, NotFound
from groundscribe.accounts.first_run import setup_required
from groundscribe.accounts.management import COMMAND_LINE, AccountManager
from groundscribe.api.asgi import served_site
from groundscribe.api.openapi import contract_app, contract_path, export_schema
from groundscribe.app.bootstrap import JOB_FAILURE_HOOKS, JOB_HANDLERS, blob_root, build_runtime
from groundscribe.app.migrate import upgrade_database
from groundscribe.config import load_env_file
from groundscribe.jobs.settings import worker_jobs
from groundscribe.jobs.worker import Worker
from groundscribe.observability.logging import configure_logging
from groundscribe.paths import DATA_DIR_ENV, DataDirectoryNotWritable, ensure_data_dir, web_root
from groundscribe.storage.blob_store import BlobStore
from groundscribe.storage.prune import delete_unreferenced, unreferenced_blobs

#: How long a stopping server waits for open connections, in seconds. A job's
#: event stream stays open as long as the job runs, and would otherwise hold
#: the process up until it ended.
CONNECTION_GRACE_SECONDS = 3

#: Addresses that mean "every interface", which is not something to open in a browser.
_EVERY_INTERFACE = frozenset({"0.0.0.0", "::"})

BUILD_WEB_APP = (
    "The web app has not been built, so only the API is served (under /api). "
    "Build it with: npm --prefix frontend ci && npm --prefix frontend run build"
)
FIRST_RUN = "No accounts exist yet: open the address above to create the administrator account."
NO_CONTRACT_PATH = (
    "This is not a checkout, so there is no contracts/openapi.json to write. "
    "Say where to write the contract with --path."
)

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
storage_app = typer.Typer(help="Maintain stored content.", no_args_is_help=True)
app.add_typer(users_app, name="users")
app.add_typer(storage_app, name="storage")


@app.callback()
def main() -> None:
    """Load the machine's ``.env`` before any command reads its settings."""
    load_env_file()


@app.command("serve")
def serve(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    data_dir: Annotated[
        Path | None,
        typer.Option(help="Where the database, stored content and keys are kept."),
    ] = None,
    no_worker: Annotated[
        bool,
        typer.Option("--no-worker", help="Run no jobs here; workers are run separately."),
    ] = False,
) -> None:
    """Migrate the database, then serve the API, the web app and the worker in one process."""
    if data_dir is not None:
        # Through the environment, so the migration and the runtime read one setting.
        os.environ[DATA_DIR_ENV] = str(data_dir.resolve())
    try:
        ensure_data_dir()
    except DataDirectoryNotWritable as refusal:
        typer.echo(str(refusal), err=True)
        raise typer.Exit(code=1) from refusal
    upgrade_database()

    config = uvicorn.Config(
        served_site(with_worker=not no_worker),
        host=host,
        port=port,
        # Whether forwarded headers are believed is the application's own
        # setting (GROUNDSCRIBE_TRUST_PROXY); the server must not decide too.
        proxy_headers=False,
        timeout_graceful_shutdown=CONNECTION_GRACE_SECONDS,
    )
    # Bound before the address is announced, so a port in use is reported instead.
    listening = config.bind_socket()
    typer.echo(f"GroundScribe is running at {_address(host, port)}")
    if web_root() is None:
        typer.echo(BUILD_WEB_APP)
    if setup_required(build_runtime()):
        typer.echo(FIRST_RUN)
    uvicorn.Server(config).run(sockets=[listening])


def _address(host: str, port: int) -> str:
    """The URL to open for a server listening on ``host`` and ``port``."""
    if host in _EVERY_INTERFACE:
        host = "localhost"
    return f"http://[{host}]:{port}" if ":" in host else f"http://{host}:{port}"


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
        transaction=build_runtime().transaction,
        handlers=JOB_HANDLERS,
        on_failed=JOB_FAILURE_HOOKS,
        worker_id=worker_id,
        concurrency=worker_jobs(),
    )
    if once:
        reclaimed = worker.recover()
        done = asyncio.run(worker.run_until_idle())
        typer.echo(f"reclaimed {len(reclaimed)} job(s), ran {len(done)} job(s)")
        return
    asyncio.run(worker.run_forever(poll_seconds=poll_seconds))


@contracts_app.command("export")
def contracts_export(
    path: Annotated[
        Path | None,
        typer.Option(help="Where to write the contract. In a checkout: contracts/openapi.json."),
    ] = None,
) -> None:
    """Write the OpenAPI contract the frontend's types are generated from."""
    target = path or contract_path()
    if target is None:
        typer.echo(NO_CONTRACT_PATH, err=True)
        raise typer.Exit(code=1)
    typer.echo(f"wrote {export_schema(contract_app(), target)}")


@db_app.command("upgrade")
def db_upgrade() -> None:
    """Migrate the configured database to the latest schema."""
    upgrade_database()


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


@storage_app.command("prune")
def storage_prune(
    apply: Annotated[
        bool, typer.Option("--apply", help="Delete what is found. Without it, only report.")
    ] = False,
) -> None:
    """Find stored files that nothing refers to any more, and with --apply delete them.

    Replaced autosaves and deleted projects leave their bytes behind. Files
    written or used in the last hour are always kept, so this is safe to run
    while the application is running.
    """
    runtime = build_runtime()
    store = BlobStore(blob_root())
    with runtime.read_transaction() as session:
        found = unreferenced_blobs(session, store, now=runtime.clock())
    if not apply:
        typer.echo(
            f"{len(found)} stored file(s) are no longer referenced. "
            "Run again with --apply to delete them."
        )
        return
    deleted = delete_unreferenced(store, found, now=runtime.clock())
    typer.echo(f"Deleted {deleted} stored file(s) that were no longer referenced.")


def run() -> None:
    """Console-script entry point."""
    app()


__all__ = ["app", "run"]
