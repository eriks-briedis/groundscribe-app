"""The HTTP interface. Its generated OpenAPI schema is the contract the frontend is built from."""

from __future__ import annotations

from groundscribe.api.app import create_app

__all__ = ["create_app"]
