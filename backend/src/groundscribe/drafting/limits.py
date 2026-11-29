"""What a draft reads, sends and may produce, in one place."""

from __future__ import annotations

#: Characters of source text sent with one draft.
MAX_SOURCE_CHARS = 60_000

#: Characters of the writer's own earlier drafts sent as a sample of their voice.
MAX_VOICE_SAMPLE_CHARS = 6_000

MAX_DRAFTS_PER_MINUTE = 5

#: How long the article is asked to be, and the output budget that allows for it.
#: Keyed by the name of the length; the budget leaves room for a model that
#: thinks before it writes, which spends the same budget.
WORDS_BY_LENGTH: dict[str, int] = {"short": 600, "medium": 1_200, "long": 2_000}
OUTPUT_TOKENS_BY_LENGTH: dict[str, int] = {"short": 2_000, "medium": 4_000, "long": 6_500}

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
