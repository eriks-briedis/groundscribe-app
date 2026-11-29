"""Which source of a project an item of an import is the same as.

A source is recognised by its origin, which is what an importer states about
where the original lives. Without an origin the title is all there is, and it
matches only a source that has none either: a source with an origin is the
original of something, and a title that happens to equal it is not a reason to
overwrite it. Where several match (the web app lets titles repeat) the oldest
is the one.

Only sources that are evidence are matched. A source the writer marked as an
existing draft is theirs, and an import never replaces it, whatever it is
called.

One more case: an item that states an origin and matches no source by it may
be the original of a source that has none, added in the web app or imported
without one. If the bytes are the same it is that source, and committing records
where it came from.
"""

from __future__ import annotations

from dataclasses import dataclass

from groundscribe.importing.schemas import PreviewAction
from groundscribe.sources.enums import SourceRole
from groundscribe.sources.models import Source, SourceRevision


@dataclass(frozen=True)
class Identity:
    """What recognises a source: its origin if it has one, else its title."""

    origin: str | None
    title: str

    @property
    def key(self) -> tuple[str, str]:
        """What two items of one batch must not share."""
        return ("origin", self.origin) if self.origin is not None else ("title", self.title)

    @property
    def described(self) -> str:
        return "origin" if self.origin is not None else "title"


class Catalogue:
    """A project's sources, found by identity."""

    def __init__(self, held: list[tuple[Source, SourceRevision]]) -> None:
        #: Every source of the project, whatever its role: what the limit counts.
        self.size = len(held)
        self._by_origin: dict[str, tuple[Source, SourceRevision]] = {}
        self._by_title: dict[str, tuple[Source, SourceRevision]] = {}
        self._without_origin: list[tuple[Source, SourceRevision]] = []
        for source, revision in held:
            if source.role is not SourceRole.SOURCE:
                continue
            if source.origin is not None:
                self._by_origin.setdefault(source.origin, (source, revision))
            else:
                self._by_title.setdefault(source.name, (source, revision))
                self._without_origin.append((source, revision))

    def find(
        self, identity: Identity, content_hash: str, claimed: set[str]
    ) -> tuple[Source, SourceRevision] | None:
        """The source ``identity`` is, if it is one; it is then in ``claimed``.

        ``claimed`` holds the sources earlier items of the same batch matched, which
        a later item cannot also be recognised as by its bytes.
        """
        if identity.origin is None:
            found = self._by_title.get(identity.title)
        else:
            found = self._by_origin.get(identity.origin) or self._same_bytes(
                identity, content_hash, claimed
            )
        if found is not None:
            claimed.add(found[0].id)
        return found

    def _same_bytes(
        self, identity: Identity, content_hash: str, claimed: set[str]
    ) -> tuple[Source, SourceRevision] | None:
        """A source without an origin that holds these bytes, the one of this title first."""
        candidates = [
            held
            for held in self._without_origin
            if held[1].content_hash == content_hash and held[0].id not in claimed
        ]
        named = [held for held in candidates if held[0].name == identity.title]
        return next(iter(named or candidates), None)


def decide(found: tuple[Source, SourceRevision] | None, content_hash: str) -> PreviewAction:
    """What importing content with this hash does to the source it matched, if any."""
    if found is None:
        return PreviewAction.ADD
    return (
        PreviewAction.UNCHANGED if found[1].content_hash == content_hash else PreviewAction.UPDATE
    )


__all__ = ["Catalogue", "Identity", "decide"]
