"""What a run of edits reads, sends and may produce, in one place."""

from __future__ import annotations

#: Characters of the article around the passage, as Markdown, sent with one group.
MAX_ARTICLE_CHARS = 24_000

#: Characters of the headings of the parts of the article that are left out.
MAX_OUTLINE_CHARS = 3_000

#: The passage a group of comments is about, as Markdown. A longer one is not rewritten in one go.
MAX_SCOPE_CHARS = 12_000

#: The words of all the comments of one group together. Each is at most 2,000 characters,
#: and a group can hold as many as a run does, which is more than one request can carry.
MAX_INSTRUCTIONS_CHARS = 8_000

#: Source passages sent with one group, and the most characters of them.
MAX_PASSAGES = 12
MAX_PASSAGE_CHARS_IN_ALL = 16_000

#: Bounds the model's answer is held to.
MAX_REPLACEMENT_CHARS = 40_000
MAX_NOTE_CHARS = 600
MAX_REASON_CHARS = 400
MAX_SUGGESTION_QUOTE_CHARS = 2_000

MAX_EDIT_REQUESTS_PER_MINUTE = 6
