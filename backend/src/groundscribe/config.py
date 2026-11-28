"""Configuration a machine holds rather than the repository.

Where the database, the blobs and the keys live is a fact about one machine, so
it goes in a ``.env`` file git is told to ignore. This reads that file.

A parser rather than a dependency: what it does is a dozen lines, and what it
must *not* do is easier to hold to in code that reads in one screen.
"""

from __future__ import annotations

import os
from collections.abc import MutableMapping
from pathlib import Path

from groundscribe.paths import checkout_root

#: Where the file lives unless a caller says otherwise.
ENV_FILE = ".env"


def load_env_file(
    path: Path | None = None,
    *,
    environ: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """Read ``KEY=value`` pairs into ``environ``, returning what the file held.

    The environment always wins. A deployment that exports a setting and also
    happens to have a stale file next to the checkout must run with what it was
    given — a file that could silently replace real configuration would make
    "what is this process actually using?" unanswerable.

    Without ``path`` the file is the checkout's; an installed package has no
    checkout and reads none. A missing file is not an error: most installations
    set real environment variables and have no file at all. A malformed *line*
    is an error, because the alternative is a setting that is quietly not
    applied.
    """
    target = environ if environ is not None else os.environ
    source = path if path is not None else _default_file()
    if source is None or not source.exists():
        return {}

    values: dict[str, str] = {}
    for number, raw in enumerate(source.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("export ").strip()
        if "=" not in line:
            raise ValueError(f"{source}: line {number} is not KEY=value: {raw!r}")
        key, _, value = line.partition("=")
        values[key.strip()] = _unquote(value.strip())

    for key, value in values.items():
        target.setdefault(key, value)
    return values


def _default_file() -> Path | None:
    checkout = checkout_root()
    return checkout / ENV_FILE if checkout is not None else None


def _unquote(value: str) -> str:
    """Drop one matching pair of surrounding quotes, if there is one.

    Quotes are how a person writes a value with spaces at either end; anything
    more elaborate — escapes, interpolation, multi-line values — is deliberately
    not supported, because a configuration file nobody can predict the meaning of
    is worse than one that refuses.
    """
    for quote in ('"', "'"):
        if len(value) >= 2 and value.startswith(quote) and value.endswith(quote):
            return value[1:-1]
    return value


__all__ = ["ENV_FILE", "load_env_file"]
