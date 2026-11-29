"""Proposing edits for the writer's comments with the writer's model.

A run takes comments that are waiting, finds the text each one marks, answers
groups of overlapping comments together, and stores what the model suggests as
proposals. The model proposes; nothing it says is stored until the code here has
checked it against the text it came from. The job never changes the article: the
web app applies a proposal the writer accepts, and the ordinary save stores it.
"""

from __future__ import annotations
