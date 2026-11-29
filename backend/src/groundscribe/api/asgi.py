"""The servable applications.

:func:`served_app` is the API alone, for a development server that reloads it
(``uvicorn --factory groundscribe.api.asgi:served_app``) behind Vite's proxy.
:func:`served_site` is the whole installation in one application, which is what
``groundscribe serve`` runs.

Separate from :mod:`groundscribe.api.app`, which builds an application around
whatever runtime it is given, and from :mod:`groundscribe.api.openapi`, whose
application exists only to be described. A factory rather than a module-level
instance, so importing this module is not itself an attempt to serve.
"""

from __future__ import annotations

from fastapi import FastAPI
from starlette.applications import Starlette

from groundscribe.api.access import require_session
from groundscribe.api.access_log import hide_setup_tokens
from groundscribe.api.app import create_app
from groundscribe.api.http import HttpSettings
from groundscribe.api.key_access import require_access_key
from groundscribe.api.site import create_site
from groundscribe.app.bootstrap import JOB_FAILURE_HOOKS, JOB_HANDLERS, build_runtime
from groundscribe.config import load_env_file
from groundscribe.jobs.settings import worker_jobs
from groundscribe.jobs.worker import Worker
from groundscribe.observability.logging import configure_logging
from groundscribe.paths import web_root

#: The name the worker inside the serving process reports itself as.
SERVE_WORKER_ID = "serve"


def served_app() -> FastAPI:
    """The local installation: its ``.env`` loaded, its logs structured, its routes closed.

    Closed to a session on every route, and to an access key on ``/mcp``.
    """
    load_env_file()
    configure_logging()
    hide_setup_tokens()
    return create_app(
        runtime_factory=build_runtime,
        access_check=require_session,
        key_check=require_access_key,
        http_settings=HttpSettings.from_env(),
    )


def served_site(*, with_worker: bool = True) -> Starlette:
    """The API under ``/api``, the built web app if there is one, and the worker."""
    worker = (
        Worker(
            transaction=build_runtime().transaction,
            handlers=JOB_HANDLERS,
            on_failed=JOB_FAILURE_HOOKS,
            worker_id=SERVE_WORKER_ID,
            concurrency=worker_jobs(),
        )
        if with_worker
        else None
    )
    return create_site(served_app(), web_root=web_root(), worker=worker)


__all__ = ["SERVE_WORKER_ID", "served_app", "served_site"]
