"""What a save or restore owes the article beyond storing the document.

The claims and the comments of an article are kept in step with the marks of its
document. Each knows nothing of the other; this is the one place that says both
are told, in the save's transaction.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from groundscribe.api.claim_access import claim_reconciler
from groundscribe.comments.sync import reconcile as reconcile_comments
from groundscribe.document import Document
from groundscribe.projects.models import Article
from groundscribe.projects.saving import Reconcile


def document_reconciler(session: Session) -> Reconcile:
    """Tell the article's claims and comments of its new head document."""
    reconcile_claims = claim_reconciler(session)

    def reconcile(
        article: Article, document: Document, revision_ordinal: int, now: datetime
    ) -> None:
        reconcile_claims(article, document, revision_ordinal, now)
        reconcile_comments(session, article, document, revision_ordinal, now)

    return reconcile


__all__ = ["document_reconciler"]
