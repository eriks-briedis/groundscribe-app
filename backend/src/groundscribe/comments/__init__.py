"""Comments on selected text, and the edits a model proposes for them.

A comment is a mark in the document that carries only an id, plus a row here
with the writer's instruction. A run of the ``propose_edits`` job (see
:mod:`groundscribe.editing`) answers comments with proposals: stored text the
writer accepts or rejects. Nothing here changes the article, and nothing here
calls a model.
"""

from __future__ import annotations
