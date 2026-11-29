"""What a draft reads, sends and may produce, in one place."""

from __future__ import annotations

#: Characters of source text sent with one draft.
MAX_SOURCE_CHARS = 60_000

#: Characters of the writer's own earlier drafts sent as a sample of their voice.
MAX_VOICE_SAMPLE_CHARS = 6_000

MAX_DRAFTS_PER_MINUTE = 5

#: How long the article is asked to be, as the fewest and the most words, and the output
#: budget that allows for it. Keyed by the name of the length. The most is a limit the prompt
#: states as one, because a model asked for "about" a number goes over it; the fewest keeps a
#: short draft from being a sketch. The prompt keeps the article to its length; the budget is only
#: a ceiling that stops a runaway answer. It is several times the article, because a model that
#: thinks before it writes spends the same budget on its thinking, and a budget sized to the
#: article alone cuts such a model off before it has written anything.
WORDS_BY_LENGTH: dict[str, tuple[int, int]] = {
    "short": (400, 600),
    "medium": (900, 1_200),
    "long": (1_500, 2_000),
}
OUTPUT_TOKENS_BY_LENGTH: dict[str, int] = {"short": 16_000, "medium": 20_000, "long": 24_000}

#: Bounds on what the writer enters.
MAX_POINTERS_CHARS = 8_000
MAX_NOTES_CHARS = 8_000
MAX_READER_CHARS = 500
MAX_VOICE_CHARS = 2_000

#: A stream is shown to the writer in pieces of at least this many characters,
#: or whatever has arrived after this many seconds, never one piece per token.
DELTA_CHARS = 200
DELTA_SECONDS = 0.4

#: How often a stream asks whether the job was cancelled.
CANCEL_CHECK_SECONDS = 0.5
