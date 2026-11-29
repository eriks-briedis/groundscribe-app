"""Capturing the application's log records exactly as a handler receives them."""

from __future__ import annotations

import json
import logging
from typing import Any

from groundscribe.observability.logging import JSONFormatter


class Captured(logging.Handler):
    """Keeps the records exactly as a handler receives them, and their JSON form."""

    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []
        self.setFormatter(JSONFormatter())

    def emit(self, record: logging.LogRecord) -> None:
        # One handler on a logger and on its parent receives a record twice.
        if not any(seen is record for seen in self.records[-8:]):
            self.records.append(record)

    def lines(self) -> list[dict[str, Any]]:
        return [json.loads(self.format(record)) for record in self.records]

    def events(self) -> list[str]:
        return [line["event"] for line in self.lines()]

    def received(self) -> str:
        """Everything a third-party handler could read off the records."""
        return " ".join(f"{record.getMessage()} {record.__dict__}" for record in self.records)

    def everything(self) -> str:
        """Every way a record can be read: as received, as our JSON, and as a plain handler's text.

        The last is what any handler without our formatter prints, so it carries
        a record's ``exc_info`` as a traceback, exception message included.
        """
        plain = logging.Formatter()
        return "\n".join(
            [
                self.received(),
                *(self.format(record) for record in self.records),
                *(plain.format(record) for record in self.records),
            ]
        )


__all__ = ["Captured"]
