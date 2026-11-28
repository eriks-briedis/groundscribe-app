"""A short, human name for a browser, from its ``User-Agent``.

Only good enough to tell a person's own sessions apart in a list. Nothing is
decided from it.
"""

from __future__ import annotations

UNKNOWN = "Unknown browser"

#: How much of the raw header is kept.
MAX_USER_AGENT_LENGTH = 512

# Order matters: Edge and Opera also say "Chrome", and Chrome also says "Safari".
_BROWSERS: tuple[tuple[str, str], ...] = (
    ("Edg/", "Edge"),
    ("OPR/", "Opera"),
    ("Firefox/", "Firefox"),
    ("Chrome/", "Chrome"),
    ("Safari/", "Safari"),
)

# Order matters: Android also says "Linux", and iOS also says "Mac OS X".
_SYSTEMS: tuple[tuple[str, str], ...] = (
    ("Windows", "Windows"),
    ("Android", "Android"),
    ("iPhone", "iOS"),
    ("iPad", "iOS"),
    ("Mac OS X", "macOS"),
    ("Linux", "Linux"),
)


def _first_match(user_agent: str, names: tuple[tuple[str, str], ...]) -> str | None:
    return next((name for marker, name in names if marker in user_agent), None)


def session_label(user_agent: str) -> str:
    """For example "Firefox on Linux"; "Unknown browser" when nothing is recognised."""
    browser = _first_match(user_agent, _BROWSERS)
    if browser is None:
        return UNKNOWN
    system = _first_match(user_agent, _SYSTEMS)
    return browser if system is None else f"{browser} on {system}"


__all__ = ["MAX_USER_AGENT_LENGTH", "UNKNOWN", "session_label"]
