"""Structured logs that can be joined back to the stored records.

Something failed overnight, an operator has a line of log, and they need the
rows behind it. A line reading ``job failed`` is a dead end; the same line
carrying its ids is a query.

**An unknown id is absent, not null.** A ``job_id: null`` on every line that has
no job makes the field useless as a filter.

**Redaction happens before ``logging`` sees the record.** The event name, the
fields and the traceback are all redacted at the call site, so a handler a
deployment attaches itself — a syslog shipper, an aggregator — receives material
that is already safe. The formatter redacts again, which covers lines written
through a plain logger rather than an :class:`EventLogger`.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import IO, Any

from groundscribe.provenance.redaction import Redactor

#: The correlation vocabulary. Exhaustive and named: a component that invented
#: another would produce a field only it sets, and a filter on that field would
#: silently exclude everything else.
CORRELATION_FIELDS: tuple[str, ...] = (
    "user_id",
    "project_id",
    "article_id",
    "operation_id",
    "job_id",
    "model_invocation_id",
)

#: The root every groundscribe logger hangs from, so one handler configures all
#: of them and a deployment can raise or silence the whole application by name.
LOGGER_ROOT = "groundscribe"

#: Keys a caller's field may not take: a line whose ``level`` or ``job_id`` was
#: supplied as a free-form field says nothing reliable.
RESERVED_FIELDS = frozenset(
    {"timestamp", "level", "logger", "event", "traceback", *CORRELATION_FIELDS}
)

_FIELDS_ATTRIBUTE = "groundscribe_fields"


@dataclass(frozen=True)
class Correlation:
    """The ids that say which user, project, article, operation, job and call a line is about.

    A value, not a context: it is passed explicitly, so two concurrent jobs in
    one process cannot end up sharing one.
    """

    user_id: str | None = None
    project_id: str | None = None
    article_id: str | None = None
    operation_id: str | None = None
    job_id: str | None = None
    model_invocation_id: str | None = None

    def as_dict(self) -> dict[str, str]:
        """Only the ids that are known. Absent means unknown, never null."""
        return {
            field: value
            for field in CORRELATION_FIELDS
            if isinstance(value := getattr(self, field), str) and value
        }


class JSONFormatter(logging.Formatter):
    """One JSON object per line: searchable by field rather than by sentence."""

    def __init__(self, *, redactor: Redactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor or Redactor()

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            # An aware ISO-8601 instant, so lines from machines in different
            # zones interleave correctly.
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": self._redactor.redact_text(record.getMessage()),
        }
        entry.update(getattr(record, _FIELDS_ATTRIBUTE, {}))
        if record.exc_info:
            entry["traceback"] = self._redactor.redact_text(self.formatException(record.exc_info))
        return json.dumps(entry, default=str, sort_keys=False)


class EventLogger:
    """Emits correlated, redacted events onto an ordinary :mod:`logging` logger."""

    def __init__(self, logger: logging.Logger, *, redactor: Redactor | None = None) -> None:
        self._logger = logger
        self._redactor = redactor or Redactor()

    def info(self, event: str, correlation: Correlation | None = None, **fields: Any) -> None:
        self.log(logging.INFO, event, correlation, **fields)

    def warning(self, event: str, correlation: Correlation | None = None, **fields: Any) -> None:
        self.log(logging.WARNING, event, correlation, **fields)

    def error(
        self,
        event: str,
        correlation: Correlation | None = None,
        *,
        exception: BaseException | None = None,
        **fields: Any,
    ) -> None:
        self.log(logging.ERROR, event, correlation, exception=exception, **fields)

    def log(
        self,
        level: int,
        event: str,
        correlation: Correlation | None = None,
        *,
        exception: BaseException | None = None,
        **fields: Any,
    ) -> None:
        """Write one event, with its ids, having removed anything secret first.

        ``exception`` is logged as traceback *text* rather than handed to
        ``logging`` as ``exc_info``: an exception message is where a credential
        most often ends up by accident, and a handler given the live exception
        would format it unredacted.
        """
        collisions = RESERVED_FIELDS & set(fields)
        if collisions:
            raise ValueError(
                f"{', '.join(sorted(collisions))} may not be passed as a field: "
                "the correlation ids are the part of a line that has to be trusted"
            )
        entry: dict[str, Any] = correlation.as_dict() if correlation is not None else {}
        entry.update(self._redactor.redact_payload(_json_shaped(fields)))
        if exception is not None:
            entry["traceback"] = self._redactor.redact_text(
                "".join(traceback.format_exception(exception))
            )
        self._logger.log(level, self._redactor.redact_text(event), extra={_FIELDS_ATTRIBUTE: entry})


def _json_shaped(fields: Mapping[Any, Any]) -> dict[str, Any]:
    """``fields`` as the JSON a line will hold, made before redaction, not after.

    The redactor reads text and JSON containers. An exception, a tuple or a set
    would pass through it untouched and be turned into text by the formatter,
    with whatever secret its message carried.
    """
    return {str(key): _as_json(value) for key, value in fields.items()}


def _as_json(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float | str):
        return value
    if isinstance(value, Mapping):
        return _json_shaped(value)
    if isinstance(value, list | tuple | set | frozenset):
        return [_as_json(item) for item in value]
    return str(value)


def event_logger(name: str, *, redactor: Redactor | None = None) -> EventLogger:
    """The correlated logger for one module, under the application's root."""
    return EventLogger(logging.getLogger(name), redactor=redactor)


def configure_logging(
    *, level: int = logging.INFO, stream: IO[str] | None = None
) -> logging.Logger:
    """Install the JSON handler on the application's root logger, once.

    Idempotent, because more than one entry point configures logging and a
    process that ran two would otherwise report every line twice.

    Only groundscribe's own tree is touched, and only by *adding*: reconfiguring
    the root logger would reformat every library in the process, and replacing
    this logger's handlers would detach whatever else attached one.
    """
    logger = logging.getLogger(LOGGER_ROOT)
    logger.setLevel(level)
    if not any(isinstance(handler.formatter, JSONFormatter) for handler in logger.handlers):
        handler = logging.StreamHandler(stream or sys.stderr)
        handler.setFormatter(JSONFormatter())
        logger.addHandler(handler)
    # Propagating would hand each record to the root logger's handler as well
    # and print every event a second time, unstructured.
    logger.propagate = False
    return logger


__all__ = [
    "CORRELATION_FIELDS",
    "LOGGER_ROOT",
    "RESERVED_FIELDS",
    "Correlation",
    "EventLogger",
    "JSONFormatter",
    "configure_logging",
    "event_logger",
]
