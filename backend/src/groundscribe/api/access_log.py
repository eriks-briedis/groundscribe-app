"""Keeping one-time link tokens out of the server's access log.

A setup or reset token is part of the URL the browser requests, both for the
page a link opens (``/setup/<token>``) and for the API call that page makes
(``/setup/tokens/<token>``), and the server logs each request's URL. The token
is single-use and short-lived, but a log file is read by more people than
should be able to set somebody's password.
"""

from __future__ import annotations

import logging
import re

ACCESS_LOGGER = "uvicorn.access"

_SETUP_TOKEN = re.compile(r"(/setup/(?:tokens/)?)([^/?#\s]+)")

#: What may follow ``/setup/`` without being a token: the first-run route, and
#: the token route requested with no token.
_NOT_A_TOKEN = frozenset({"admin", "tokens"})


def _redact(match: re.Match[str]) -> str:
    if match.group(2) in _NOT_A_TOKEN:
        return match.group(0)
    return f"{match.group(1)}[REDACTED]"


class HideSetupTokens(logging.Filter):
    """Replaces the token in a logged ``/setup/<token>`` or ``/setup/tokens/<token>`` path."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                _SETUP_TOKEN.sub(_redact, arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


def hide_setup_tokens() -> None:
    """Install the filter on the access logger, once."""
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(isinstance(existing, HideSetupTokens) for existing in logger.filters):
        logger.addFilter(HideSetupTokens())


__all__ = ["ACCESS_LOGGER", "HideSetupTokens", "hide_setup_tokens"]
