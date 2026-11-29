"""Revising the whole article with the writer's model, to answer notes on the article as a whole.

The writer leaves notes that belong to no passage (about structure, voice, style);
the model writes a revision of the whole article that answers them, and the writer
takes it entirely or not at all. The job returns Markdown and never touches the
article: the web app compares it with the saved text, and replaces the article
only when the writer accepts. Nothing here changes the article.
"""

from __future__ import annotations
