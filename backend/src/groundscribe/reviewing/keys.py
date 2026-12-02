"""What makes two requests for a review the same work, apart from the rest of the package so that
the other jobs that write against the article can ask whether a review is being written."""

from __future__ import annotations


def review_key(article_id: str) -> str:
    """What makes two requests the same work: one live review per article."""
    return f"review:{article_id}"


__all__ = ["review_key"]
