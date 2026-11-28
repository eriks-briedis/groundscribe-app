"""The whole installation as one application: the API, the web app and the worker.

What ``groundscribe serve`` runs. The API application is mounted unchanged
under ``/api``, which is where the web app looks for it (in development Vite
proxies that prefix to a separate API process, so one build of the web app
works in both). Everything else is the web app: its files, and its page for any
other path, so a client-side route such as ``/projects/abc/editor`` survives a
reload.

The page is served to anyone. It holds no data; the web app asks the API who is
signed in and redirects to sign-in itself, and the API still answers 401 to a
call without a session. Nothing under ``/api`` ever falls through to the page,
so a mistyped API path is a JSON refusal and never HTML.

The worker, when one is given, runs from start-up to shutdown in a thread of
its own. Its database work is synchronous and may wait on a lock, which must
never stop the server's event loop answering requests.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import BaseRoute, Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from groundscribe.api.app import RESPONSE_HEADERS, health
from groundscribe.jobs.worker import Worker, WorkerThread

#: Where the web app expects the API.
API_PREFIX = "/api"

#: The directory of the build whose file names carry a hash of their content.
HASHED_ASSETS = "assets"

#: A hashed file never changes under its name, so a browser may keep it for good.
IMMUTABLE = "public, max-age=31536000, immutable"

#: The page names the current hashed files, so it is revalidated on every load:
#: otherwise an upgrade would not reach a browser until its cache expired.
REVALIDATE = "no-cache"

#: What the page may load and talk to: this origin and nothing else.
#:
#: Scripts are strict; the build emits no inline script. Styles allow inline
#: because the editor needs it: Tiptap adds a ``<style>`` element for its base
#: rules and ProseMirror writes ``style`` attributes on the nodes it renders.
#: ``data:`` is allowed for fonts and images because the build inlines files
#: under four kilobytes as data URIs, which today includes two font subsets.
CONTENT_SECURITY_POLICY = "; ".join(
    (
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "font-src 'self' data:",
        "img-src 'self' data:",
        "connect-src 'self'",
        "object-src 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "frame-ancestors 'none'",
    )
)

NO_SNIFF = {"X-Content-Type-Options": "nosniff"}

PAGE_HEADERS = {
    "Cache-Control": REVALIDATE,
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "Referrer-Policy": "same-origin",
    **NO_SNIFF,
}

#: How long shutdown waits for the job in hand before handing it back to the
#: queue. Shorter than the ten seconds a container runtime allows before it
#: kills the process, so the job is released rather than left to expire.
WORKER_GRACE_SECONDS = 5.0

Lifespan = Callable[[Starlette], AbstractAsyncContextManager[None]]


class HashedAssets(StaticFiles):
    """The build's hashed files, served to be cached for good."""

    def file_response(
        self,
        full_path: str | os.PathLike[str],
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        response.headers["Cache-Control"] = IMMUTABLE
        response.headers.update(NO_SNIFF)
        return response


def create_site(
    api: FastAPI,
    *,
    web_root: Path | None,
    worker: Worker | None = None,
    worker_grace_seconds: float = WORKER_GRACE_SECONDS,
) -> Starlette:
    """Put ``api`` under ``/api``, the web app in ``web_root`` everywhere else.

    Without a ``web_root`` only the API is served. Without a ``worker`` no jobs
    run in this process, which is what an installation with separate worker
    processes wants.
    """
    routes: list[BaseRoute] = [
        # Also at the root, where a load balancer or container healthcheck looks.
        Route("/health", _health),
        # A mount matches only below its prefix; the bare prefix belongs to the
        # API too, not to the page.
        Route(API_PREFIX, _not_found),
        Mount(API_PREFIX, app=api),
    ]
    if web_root is not None:
        root = web_root.resolve()
        hashed = root / HASHED_ASSETS
        if hashed.is_dir():
            routes.append(Mount(f"/{HASHED_ASSETS}", app=HashedAssets(directory=hashed)))
        routes.append(Route("/{path:path}", _page_endpoint(root)))
    lifespan = _run_worker(worker, worker_grace_seconds) if worker is not None else None
    return Starlette(routes=routes, lifespan=lifespan)


def _health(_request: Request) -> Response:
    return JSONResponse(health().model_dump(), headers=RESPONSE_HEADERS)


def _not_found(_request: Request) -> Response:
    return JSONResponse(status_code=404, content={"detail": "Not Found"}, headers=RESPONSE_HEADERS)


def _page_endpoint(root: Path) -> Callable[[Request], Response]:
    """Serve a file of the build if the path names one, the page otherwise."""
    page = root / "index.html"

    def endpoint(request: Request) -> Response:
        asked = (root / request.path_params["path"]).resolve()
        # Resolved before it is compared, so ``..`` cannot reach outside the build.
        found = asked.is_relative_to(root) and asked.is_file()
        return FileResponse(asked if found else page, headers=PAGE_HEADERS)

    return endpoint


def _run_worker(worker: Worker, grace_seconds: float) -> Lifespan:
    """Run ``worker`` for as long as the server is up.

    The server owns the process's signals, so the worker installs none. On
    shutdown it is asked to stop, which lets the job in hand finish; a job
    still running after the grace period is interrupted and handed back to the
    queue, to be run again on the next start.
    """

    @asynccontextmanager
    async def lifespan(_site: Starlette) -> AsyncIterator[None]:
        running = WorkerThread(worker)
        running.start()
        try:
            yield
        finally:
            running.stop()
            if not await asyncio.to_thread(running.join, grace_seconds):
                running.stop()
                await asyncio.to_thread(running.join)

    return lifespan


__all__ = [
    "API_PREFIX",
    "CONTENT_SECURITY_POLICY",
    "HASHED_ASSETS",
    "IMMUTABLE",
    "PAGE_HEADERS",
    "REVALIDATE",
    "WORKER_GRACE_SECONDS",
    "HashedAssets",
    "create_site",
]
