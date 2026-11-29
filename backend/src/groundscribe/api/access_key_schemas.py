"""The shapes the access key routes accept and return.

Only :class:`CreatedAccessKey` has a field for the key itself, and only the
response to making one is that.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field

#: A bound on free text, far above any valid value. The real rule for a name
#: lives in the accounts package, which answers with a sentence and the name of the input.
Text = Annotated[str, Field(max_length=1024)]


class AccessKeyOut(BaseModel):
    """A key as a list shows it: enough to tell it from the others."""

    id: str
    name: str
    #: The first characters of the key, such as ``gsk_AbCd``.
    prefix: str
    created_at: datetime
    #: Null until the key is first used; kept to within a minute.
    last_used_at: datetime | None


class AccessKeyList(BaseModel):
    keys: list[AccessKeyOut]


class CreateAccessKeyRequest(BaseModel):
    name: Text


class CreatedAccessKey(AccessKeyOut):
    #: The key. Shown here, once, and kept nowhere in a form that can be read back.
    key: str


__all__ = ["AccessKeyList", "AccessKeyOut", "CreateAccessKeyRequest", "CreatedAccessKey"]
