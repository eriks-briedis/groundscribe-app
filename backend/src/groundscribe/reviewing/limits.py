"""What a review reads, sends and may produce, in one place."""

from __future__ import annotations

#: Characters of the article, as Markdown, that one review reads. The model's answer is short,
#: so this is bounded by what the model can read, not by what it can write.
MAX_ARTICLE_CHARS = 60_000

#: Claims that are not supported which are told to the model, the most serious first, and the
#: most characters of one of them.
MAX_CLAIMS = 100
MAX_CLAIM_CHARS = 600

#: Characters of the writer's line for the editor.
MAX_BRIEF_CHARS = 500

#: Notes a review keeps, the most important first.
MAX_NOTES = 30

#: The most characters of the summary. A note's words and quote are held to what a comment
#: holds, which is what an accepted note becomes (see :mod:`groundscribe.comments.limits`).
MAX_SUMMARY_CHARS = 2_000

#: The most characters of a quote that a note on the whole article keeps in its words, when the
#: passage it was about could not be found.
MAX_CONTEXT_CHARS = 200

MAX_REVIEWS_PER_MINUTE = 5

#: The output budget of the call: the notes, several times over because a model that thinks
#: before it writes spends the same budget on its thinking.
OUTPUT_TOKENS = 16_000
