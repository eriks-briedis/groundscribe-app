"""The preview as the domain code that makes it, apart from the protocol that carries it."""

from __future__ import annotations

import pytest

from account_helpers import Browser
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.models import User
from groundscribe.api.source_access import source_library
from groundscribe.app.runtime import Runtime
from groundscribe.importing.limits import MAX_ITEMS
from groundscribe.importing.previews import ImportPreviews
from groundscribe.importing.schemas import SourceInput
from groundscribe.importing.staging import Staging
from groundscribe.projects.models import Project
from project_helpers import create_project


@pytest.mark.parametrize("count", [0, MAX_ITEMS + 1])
def test_a_batch_of_none_or_of_too_many_is_refused_by_the_preview_itself(
    writer: Browser, runtime: Runtime, count: int
) -> None:
    made = create_project(writer)
    given = [SourceInput(title=f"s{number}", content="text") for number in range(count)]

    with runtime.transaction() as session:
        project = session.get_one(Project, made["id"])
        previews = ImportPreviews(
            session,
            Staging(session, runtime.blobs, clock=runtime.clock),
            source_library(session, runtime),
            clock=runtime.clock,
        )
        with pytest.raises(InvalidInput, match=r"Send between 1 and 50 sources in one call\."):
            previews.preview(session.get_one(User, project.user_id), project, given)
