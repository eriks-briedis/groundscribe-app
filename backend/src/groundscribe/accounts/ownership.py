"""The ownership rule: a row is loaded for its owner, or not at all.

Every table that holds a user's material has a ``user_id``. Code that serves a
request loads such a row through :func:`load_owned` and nowhere else. A row
that belongs to somebody else is reported exactly like one that does not exist
(:class:`~groundscribe.accounts.errors.NotFound`, which the API answers with
404), so changing an identifier in a URL reveals nothing.
"""

from __future__ import annotations

from typing import Protocol

from sqlalchemy.orm import Session

from groundscribe.accounts.errors import NotFound
from groundscribe.accounts.models import User


class Owned(Protocol):
    """A mapped row that belongs to one user."""

    @property
    def user_id(self) -> str | None: ...


def load_owned[RowT: Owned](
    session: Session, model: type[RowT], row_id: str, *, owner: User, what: str
) -> RowT:
    """The ``model`` row ``row_id`` if ``owner`` owns it; otherwise it is not found.

    ``what`` names the thing in the refusal, for example "job".
    """
    row = session.get(model, row_id)
    if row is None or row.user_id != owner.id:
        raise NotFound(f"No such {what}.")
    return row


__all__ = ["Owned", "load_owned"]
