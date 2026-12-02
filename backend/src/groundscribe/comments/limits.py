"""What comments and their runs may hold, in one place."""

from __future__ import annotations

#: Comments an article holds whose mark is in the article.
MAX_COMMENTS_PER_ARTICLE = 200

#: Comments an article keeps in all. One whose mark left the article is kept, with its edits,
#: so that undoing the removal brings it back as it was; when making a comment would pass this,
#: the ones removed longest ago are forgotten first.
MAX_COMMENTS_KEPT = 1_000

#: Comments one run answers.
MAX_COMMENTS_PER_RUN = 50

#: Edits a run may suggest outside the passage it was asked about, for each group of comments.
MAX_SUGGESTIONS_PER_GROUP = 3

MAX_BODY_CHARS = 2000
MAX_QUOTE_CHARS = 2000

#: Decisions in one request.
MAX_DECISIONS = 100
