"""Redaction applied before anything is persisted.

Product principle: *secrets and confidential material are removed
before any trace, prompt, artefact or log is written — never after*. Scrubbing
after the fact is not equivalent: the secret has already been committed to disk,
to a backup, and to whatever replicated it.

The redactor is deliberately conservative in the other direction too. Provenance
is the product; a redactor that deleted whole payloads would keep secrets out of
storage and take the audit trail with them. So every rule here replaces the
*narrowest span it can identify* with a labelled placeholder, leaving structure,
keys, and surrounding prose intact.

Three complementary rules, because no single one is sufficient:

1. **Shape** — text that looks like a credential (API key, bearer token, AWS key,
   PEM block, ``Authorization`` header, the password in a URL, ``key=value``
   assignment).
2. **Name** — any mapping value whose *key* names a credential, whatever the
   value looks like. Catches the plain-looking passphrase that no pattern knows.
3. **Registration** — literal values the runtime knows are secret. Catches what
   neither shape nor name can: an internal hostname, a customer name, a
   passphrase that reads like prose.

Plus author-marked confidential spans, for source material that is sensitive
without being a credential.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from itertools import pairwise
from typing import Any

#: Placeholder left in place of removed material. The label says *why* the span
#: was removed, which keeps a redacted record diagnosable.
PLACEHOLDER = "[REDACTED:{label}]"

#: Author-marked confidential span. Anything between the markers is dropped.
CONFIDENTIAL_OPEN = "[[CONFIDENTIAL]]"
CONFIDENTIAL_CLOSE = "[[/CONFIDENTIAL]]"

#: Words that make a key a credential on their own.
#:
#: Matched against the key's *words*, not as substrings. Substring matching
#: cannot tell ``max_tokens`` from ``access_token``, and a redactor that silently
#: eats a sampling parameter destroys the reproducibility the record exists for.
_SECRET_KEY_WORDS = frozenset(
    {
        "password",
        "passwd",
        "passphrase",
        "secret",
        "secrets",
        "credential",
        "credentials",
        "authorization",
        "token",
        "apikey",
    }
)

#: Adjacent word pairs that make a key a credential. ``key`` alone is far too
#: common to treat as secret; ``api key`` and ``private key`` are not.
_SECRET_KEY_PAIRS = frozenset(
    {
        ("api", "key"),
        ("private", "key"),
        ("secret", "key"),
        ("signing", "key"),
        ("encryption", "key"),
        ("ssh", "key"),
        ("client", "secret"),
    }
)

#: Words that turn a credential-sounding key into a *measurement* of one.
#:
#: ``token_budget`` and ``max_tokens`` are provider parameters whose values a
#: replay depends on; ``access_token`` is a secret. The exemption is
#: narrow and explicit precisely because the default leans the other way — an
#: unknown key that mentions a credential word is redacted.
_MEASUREMENT_WORDS = frozenset(
    {
        "budget",
        "count",
        "limit",
        "usage",
        "used",
        "size",
        "length",
        "max",
        "min",
        "total",
        "window",
        "estimate",
    }
)

_WORD_RE = re.compile(r"[a-z0-9]+")

# Characters of an unquoted value. Brackets are excluded so a placeholder can
# never itself be matched, which is what makes redaction idempotent.
_BARE = r"[^\s\"',;}\]\[]"

# Deliberately matches the key of *any* ``key = value``; whether it is a
# credential is decided by the same word rule the mapping path uses, so the two
# cannot drift. The value is read separately, and only for a credential, so the
# value of an ordinary key is still searched for assignments of its own.
#
# The repetitions are possessive and the key may not start inside a longer run:
# without both, a long unbroken run is retried from each of its characters and
# the match takes quadratic time, on every stored payload and every log line.
_ASSIGNMENT_RE = re.compile(
    r"(?<![\w.-])(?P<key>[A-Za-z][\w.-]*+)"
    # The separator absorbs a closing key quote so JSON-shaped text
    # (``"api_key": "..."``) matches as readily as a bare ``api_key=...``.
    r"(?P<sep>[\"']?[ \t]*+[=:][ \t]*+)"
)

# A value: quoted, and then taken whole with its spaces, or one unquoted word.
_VALUE_RE = re.compile(
    r"(?P<quote>[\"'])(?:(?!(?P=quote))[^\\\n]|\\.)*+(?P=quote)|(?P<word>" + _BARE + r"++)"
)

# The further words of an unquoted value that runs to the end of its line.
_MORE_WORDS_RE = re.compile(r"(?:[ \t]++" + _BARE + r"++)*+")

#: What may stand before a key that opens a setting rather than continues a
#: sentence: nothing, or the punctuation of a mapping or a list.
_SETTING_OPENERS = "{[(,;-"

#: Shape-based rules, applied in order. Each replaces its ``secret`` group, or
#: the whole match when it has none. PEM blocks come first so their inner lines
#: are consumed as one span rather than picked at by narrower rules.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "private_key",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
    ),
    # An Authorization header, whatever its scheme and however it is cased:
    # ``Basic`` credentials are a password in base64, not a recognisable token.
    (
        "authorization",
        re.compile(
            r"(?i)(?<![\w-])authorization[\"']?[ \t]*+[=:][ \t]*+[\"']?"
            r"(?:[a-z]++[ \t]++)?(?P<secret>[^\s\"',;\]\[]++)"
        ),
    ),
    ("bearer_token", re.compile(r"(?<=Bearer )[A-Za-z0-9._~+/-]{8,}=*")),
    # In any other case "bearer" is also an English word, so what follows must
    # look like a token: it has a digit, or is longer than a word is.
    (
        "bearer_token",
        re.compile(
            r"(?i)(?<![\w-])bearer[ \t]++"
            r"(?P<secret>(?=[A-Za-z._~+/-]*+[0-9]|[A-Za-z0-9._~+/-]{20})[A-Za-z0-9._~+/-]{8,}+=*+)"
        ),
    ),
    # The password of ``scheme://user:password@host``. The name stays: who
    # connected is provenance.
    ("url_password", re.compile(r"(?<=://)[^\s/@:\"']*+:(?P<secret>[^\s/@\"']++)(?=@)")),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9._-]{12,}")),
    ("aws_access_key_id", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
)

_CONFIDENTIAL_RE = re.compile(
    re.escape(CONFIDENTIAL_OPEN) + r".*?" + re.escape(CONFIDENTIAL_CLOSE),
    re.DOTALL,
)


def _placeholder(label: str) -> str:
    return PLACEHOLDER.format(label=label)


def is_sensitive_key(key: str) -> bool:
    """True if ``key`` names a credential.

    Word-based, not substring-based: ``max_tokens`` and ``token_budget`` are
    provider parameters whose values are provenance, while ``access_token`` is a
    secret. A substring rule cannot separate them, and quietly deleting the
    settings a replay depends on leaves records that look complete and reproduce
    nothing.

    The default still leans towards redaction — an unfamiliar key mentioning a
    credential word is treated as one — with a narrow, explicit exemption for
    keys that measure a credential rather than carry it.
    """
    words = _WORD_RE.findall(key.lower())
    if any(word in _MEASUREMENT_WORDS for word in words):
        return False
    if any(word in _SECRET_KEY_WORDS for word in words):
        return True
    return any(pair in _SECRET_KEY_PAIRS for pair in pairwise(words))


def _label_for_key(key: str) -> str:
    """A safe, readable label derived from a mapping key."""
    return re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_") or "secret"


class Redactor:
    """Removes secrets from a payload on its way to storage.

    ``secrets`` are literal values the caller knows are secret. Cheap to
    construct; the recorder holds one and passes every persisted payload
    through it.
    """

    def __init__(self, *, secrets: Iterable[str] = ()) -> None:
        # Longest first: redacting a longer secret before a shorter one that is a
        # substring of it avoids leaving a fragment of the longer value behind.
        self._secrets = sorted((s for s in secrets if s), key=len, reverse=True)

    def redact_text(self, text: str) -> str:
        """Return ``text`` with every recognised secret replaced by a placeholder."""
        # Registered literals first: they are known-certain, and removing them up
        # front means a pattern cannot half-match one and leave a remnant.
        for secret in self._secrets:
            text = text.replace(secret, _placeholder("secret"))

        text = _CONFIDENTIAL_RE.sub(_placeholder("confidential"), text)

        for label, pattern in _PATTERNS:
            text = pattern.sub(_shape_masker(label, pattern), text)

        return _mask_assignments(text)

    def redact_payload(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Return a redacted copy of a structured payload.

        A *copy*: the caller may still be holding the live request it is about to
        send, and redaction is a persistence-boundary concern, not an in-flight
        mutation.
        """
        return {key: self._redact_member(key, value) for key, value in payload.items()}

    def _redact_member(self, key: str, value: Any) -> Any:
        """Redact one mapping entry, by key name first and by value shape second."""
        if is_sensitive_key(key):
            return _placeholder(_label_for_key(key))
        return self._redact_value(value)

    def _redact_value(self, value: Any) -> Any:
        """Recurse through JSON-shaped data, redacting the strings it reaches."""
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, dict):
            return self.redact_payload(value)
        if isinstance(value, list):
            return [self._redact_value(item) for item in value]
        # Numbers, booleans and null carry no secrets and stay typed.
        return value


def _shape_masker(label: str, pattern: re.Pattern[str]) -> Callable[[re.Match[str]], str]:
    """Replaces what a shape rule found: its ``secret`` group, or all of the match."""
    group = "secret" if "secret" in pattern.groupindex else 0
    placeholder = _placeholder(label)

    def mask(match: re.Match[str]) -> str:
        whole = match.group(0)
        start, end = match.span(group)
        return whole[: start - match.start()] + placeholder + whole[end - match.start() :]

    return mask


def _mask_assignments(text: str) -> str:
    """Replace the value of every ``key=value`` credential, keeping the key visible.

    The key is retained because knowing *that* an API key was supplied is
    provenance; knowing its value is a leak.
    """
    pieces: list[str] = []
    cursor = 0
    for match in _ASSIGNMENT_RE.finditer(text):
        if match.start() < cursor or not is_sensitive_key(match.group("key")):
            continue
        value = _VALUE_RE.match(text, match.end())
        if value is None:
            continue
        end = _end_of_secret(match, value)
        if end is None:
            continue
        quote = value.group("quote") or ""
        pieces += (text[cursor : match.end()], quote, _placeholder("credential"), quote)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def _end_of_secret(key: re.Match[str], value: re.Match[str]) -> int | None:
    """Where the credential after ``key`` ends, or ``None`` if what follows is not one.

    How much is removed depends on what the text looks like, because a colon
    also ends a clause ("Her secret: she had left."):

    - a quoted value goes whole;
    - after ``=``, the one word that follows goes and the rest of the line
      stays (``token=abc user=writer``);
    - after ``:`` where a setting would stand, the rest of the line goes, since
      an unquoted value there may be several words;
    - after ``:`` inside a sentence, the next word goes unless it reads as one.
    """
    if value.group("quote") or "=" in key.group("sep"):
        return value.end()
    if _opens_a_setting(key):
        more = _MORE_WORDS_RE.match(value.string, value.end())
        assert more is not None, "the pattern also matches nothing"
        return more.end()
    return None if _reads_as_a_word(value.group("word")) else value.end()


def _opens_a_setting(match: re.Match[str]) -> bool:
    """Whether the key stands where a setting's key would, not inside a sentence."""
    text, index = match.string, match.start() - 1
    # Walked back rather than sliced: on a long line a slice per key is quadratic.
    while index >= 0 and text[index] in " \t\"'":
        index -= 1
    return index < 0 or text[index] == "\n" or text[index] in _SETTING_OPENERS


def _reads_as_a_word(value: str) -> bool:
    """Whether ``value`` is an ordinary word: letters only, capitalised at most."""
    word = value.rstrip(".!?:")
    return word.isalpha() and (word.islower() or word.istitle())
