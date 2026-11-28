"""Keeping one-time link tokens out of the server's access log.

A setup or reset token is part of the URL the browser requests, and the server
logs each request's URL. The token is single-use and short-lived, but a log
file is read by more people than should be able to set somebody's password.
"""

from __future__ import annotations

import logging
import re

ACCESS_LOGGER = "uvicorn.access"

_SETUP_TOKEN = re.compile(r"(/setup/tokens/)[^/?#\s]+")


class HideSetupTokens(logging.Filter):
    """Replaces the token in a logged ``/setup/tokens/<token>`` path."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _SETUP_TOKEN.sub(r"\1[REDACTED]", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


def hide_setup_tokens() -> None:
    """Install the filter on the access logger, once."""
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(isinstance(existing, HideSetupTokens) for existing in logger.filters):
        logger.addFilter(HideSetupTokens())


__all__ = ["ACCESS_LOGGER", "HideSetupTokens", "hide_setup_tokens"]
