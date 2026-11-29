"""Claims and evidence: the record kept for each factual passage of an article.

A claim is a mark in the document that carries only an id. Everything else
about it (its state, the source passages linked to it, why, when it was last
assessed, and its history) lives in rows keyed by that id. Nothing here calls a
model: a later step records the outcome of a check through the ledger.
"""

from __future__ import annotations
