"""Checking an article's claims against its sources with the writer's model.

A check finds the factual assertions of the article, then judges each against
passages of the writer's sources. The model proposes; nothing it says is
recorded until the code here has verified it against the text it came from.
Recording goes through the claims ledger, which refuses a result for words
that have changed since the check read them.
"""

from __future__ import annotations
