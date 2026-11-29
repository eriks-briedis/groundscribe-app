"""Drafting an article from the writer's pointers with the writer's model.

The writer says what the article should cover; the model writes a first draft
in Markdown, from the writer's sources when there are any and from the pointers
alone when there are none. The job returns Markdown and never touches the
article: the web app converts it and puts it into the editor.
"""

from __future__ import annotations
