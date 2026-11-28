"""The server's access log must not keep one-time link tokens."""

from __future__ import annotations

import logging
from collections.abc import Iterator

import pytest

from groundscribe.api.access_log import ACCESS_LOGGER, HideSetupTokens, hide_setup_tokens

TOKEN = "Zm9vYmFyYmF6cXV4LW9uZS10aW1lLXRva2Vu"


@pytest.fixture
def access_logger() -> Iterator[logging.Logger]:
    logger = logging.getLogger(ACCESS_LOGGER)
    before = list(logger.filters)
    try:
        yield logger
    finally:
        logger.filters[:] = before


def _logged(logger: logging.Logger, method: str, path: str) -> str:
    record = logger.makeRecord(
        logger.name,
        logging.INFO,
        __file__,
        0,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:50000", method, path, "1.1", 200),
        None,
    )
    assert logger.filter(record)
    return record.getMessage()


def test_a_link_token_in_a_requested_path_is_not_logged(access_logger: logging.Logger) -> None:
    hide_setup_tokens()

    for method, path in [("GET", f"/setup/tokens/{TOKEN}"), ("POST", f"/setup/tokens/{TOKEN}?x=1")]:
        line = _logged(access_logger, method, path)
        assert TOKEN not in line
        assert "/setup/tokens/[REDACTED]" in line
        assert line.endswith("200")


def test_the_token_in_the_page_a_link_opens_is_not_logged_either(
    access_logger: logging.Logger,
) -> None:
    hide_setup_tokens()

    for path in (f"/setup/{TOKEN}", f"/api/setup/tokens/{TOKEN}"):
        assert TOKEN not in _logged(access_logger, "GET", path)
    assert "/setup/[REDACTED]" in _logged(access_logger, "GET", f"/setup/{TOKEN}")


@pytest.mark.parametrize("path", ["/setup", "/setup/admin", "/api/setup/admin", "/setup/tokens"])
def test_setup_paths_that_carry_no_token_are_logged_whole(
    access_logger: logging.Logger, path: str
) -> None:
    hide_setup_tokens()

    assert f'"POST {path} HTTP/1.1"' in _logged(access_logger, "POST", path)


def test_other_paths_are_logged_as_they_were_requested(access_logger: logging.Logger) -> None:
    hide_setup_tokens()

    assert '"GET /auth/status HTTP/1.1" 200' in _logged(access_logger, "GET", "/auth/status")


def test_the_filter_is_installed_once(access_logger: logging.Logger) -> None:
    hide_setup_tokens()
    hide_setup_tokens()

    installed = [f for f in access_logger.filters if isinstance(f, HideSetupTokens)]
    assert len(installed) == 1


def test_a_record_without_positional_arguments_passes_through() -> None:
    record = logging.LogRecord(ACCESS_LOGGER, logging.INFO, __file__, 0, "started", None, None)

    assert HideSetupTokens().filter(record)
    assert record.getMessage() == "started"
