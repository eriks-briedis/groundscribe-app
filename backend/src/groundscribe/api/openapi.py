"""Generating the API contract.

The file is generated and committed, not generated at build time. A reviewer
sees the contract change in the same diff as the route that changed it, and a
test asserts that the committed file still matches the app.

Written with sorted keys and a trailing newline so regenerating produces a
minimal diff rather than a reshuffle.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi

from groundscribe.api.app import create_app
from groundscribe.app.runtime import Runtime
from groundscribe.paths import checkout_root


def contract_path() -> Path | None:
    """Where the checked-in contract lives, or ``None`` outside a checkout.

    Outside the Python package, because it belongs to the frontend as much as
    to the backend; an installed package therefore has no such file.
    """
    root = checkout_root()
    return root / "contracts" / "openapi.json" if root is not None else None


def contract_app() -> FastAPI:
    """An app built only to be described.

    The contract depends on the routes and their schemas, never on the runtime
    behind them, so the factory here refuses to run: exporting a contract must
    not need a database.
    """
    return create_app(runtime_factory=_no_runtime)


def _no_runtime() -> Runtime:
    raise RuntimeError(
        "this application exists to be described, not served; build one with a "
        "real runtime factory to handle requests"
    )


def build_schema(app: FastAPI) -> dict[str, Any]:
    """The OpenAPI document for ``app``.

    Generated fresh rather than read from ``app.openapi()``'s cache, which holds
    whatever the first caller asked for.
    """
    return get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )


def export_schema(app: FastAPI, path: Path) -> Path:
    """Write the contract to disk, returning where it went."""
    path.parent.mkdir(parents=True, exist_ok=True)
    document = json.dumps(build_schema(app), indent=2, sort_keys=True)
    path.write_text(document + "\n", encoding="utf-8")
    return path


__all__ = ["build_schema", "contract_app", "contract_path", "export_schema"]
