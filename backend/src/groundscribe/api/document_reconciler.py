"""What a save or restore owes the project beyond storing the document.

The claims and the comments of a project are kept in step with the marks of its
document. Each knows nothing of the other; this is the one place that says both
are told, in the save's transaction.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from groundscribe.api.claim_access import claim_reconciler
from groundscribe.comments.sync import reconcile as reconcile_comments
from groundscribe.document import Document
from groundscribe.projects.models import Project
from groundscribe.projects.saving import Reconcile


def document_reconciler(session: Session) -> Reconcile:
    """Tell the project's claims and comments of its new head document."""
    reconcile_claims = claim_reconciler(session)

    def reconcile(
        project: Project, document: Document, revision_ordinal: int, now: datetime
    ) -> None:
        reconcile_claims(project, document, revision_ordinal, now)
        reconcile_comments(session, project, document, revision_ordinal, now)

    return reconcile


__all__ = ["document_reconciler"]
