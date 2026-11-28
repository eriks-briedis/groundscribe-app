"""The servable application.

``uvicorn --factory groundscribe.api.asgi:served_app``.

Separate from :mod:`groundscribe.api.app`, which builds an application around
whatever runtime it is given, and from :mod:`groundscribe.api.openapi`, whose
application exists only to be described. A factory rather than a module-level
instance, so importing this module is not itself an attempt to serve.
"""

from __future__ import annotations

from fastapi import FastAPI

from groundscribe.api.access import require_session
from groundscribe.api.access_log import hide_setup_tokens
from groundscribe.api.app import create_app
from groundscribe.api.http import HttpSettings
from groundscribe.app.bootstrap import build_runtime
from groundscribe.config import load_env_file
from groundscribe.observability.logging import configure_logging


def served_app() -> FastAPI:
    """The local installation: its ``.env`` loaded, its logs structured, its routes closed."""
    load_env_file()
    configure_logging()
    hide_setup_tokens()
    return create_app(
        runtime_factory=build_runtime,
        access_check=require_session,
        http_settings=HttpSettings.from_env(),
    )


__all__ = ["served_app"]
