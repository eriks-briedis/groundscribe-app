"""An editorial review of the article by the writer's model.

The writer hands the finished article to the model as to an editor. The model reads it as
writing (its structure, clarity, language and style; whether its facts hold is the claim
check's business, and the editor is not told what the check found), says in a few sentences what
works and what does not, gives a verdict on whether the article is ready to publish, and writes
notes, each about a passage it quotes or about the article as a whole. The writer accepts a
note, which makes it an ordinary comment, or discards it. The job never touches the article and
never writes an edit: it only keeps the review, the latest one of the article.
"""

from __future__ import annotations
