"""What a revision reads, sends and may produce, in one place."""

from __future__ import annotations

from math import ceil

#: Characters of the article, as Markdown, that one revision rewrites. The model writes the
#: whole article again, and with room to think first (see :func:`output_tokens`), so what
#: can be revised is what the output budget can hold: about ten thousand tokens.
MAX_ARTICLE_CHARS = 40_000

#: Notes one revision answers, and the most characters of them together. Each note is at most
#: 2,000 characters, and an article holds up to 200 of them, which is more than one request
#: can carry.
MAX_NOTES_PER_REVISION = 50
MAX_NOTES_CHARS = 16_000

#: The most characters of the model's own comment on what it did.
MAX_NOTE_CHARS = 600

MAX_REVISIONS_PER_MINUTE = 5

#: How much text a token is, on average, for the budget below. It is an estimate that errs
#: towards fewer characters per token, so the budget is on the generous side.
CHARS_PER_TOKEN = 4

#: The output budget: the whole article again, several times over because a model that thinks
#: before it writes spends the same budget on its thinking, and a budget sized to the article
#: alone cuts such a model off before it has written anything. At least ``MIN_OUTPUT_TOKENS``,
#: which a short article would otherwise be given too little of for the thinking, and at most
#: ``MAX_OUTPUT_TOKENS``, which is a ceiling that stops a runaway answer.
OUTPUT_TOKENS_PER_ARTICLE_TOKEN = 3
MIN_OUTPUT_TOKENS = 16_000
MAX_OUTPUT_TOKENS = 32_000


def tokens_estimate(text: str) -> int:
    """About how many tokens ``text`` is."""
    return ceil(len(text) / CHARS_PER_TOKEN)


def output_tokens(article: str) -> int:
    """The output budget of the call that revises ``article``, as Markdown."""
    wanted = OUTPUT_TOKENS_PER_ARTICLE_TOKEN * tokens_estimate(article)
    return min(MAX_OUTPUT_TOKENS, max(MIN_OUTPUT_TOKENS, wanted))
