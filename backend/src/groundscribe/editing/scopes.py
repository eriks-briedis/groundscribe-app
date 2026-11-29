"""Where each comment's text is, and which comments are answered together. No model is asked.

The scope of a comment is read from its mark in the document:

- a mark inside one block: the marked range of that block, from its first marked
  character to its last;
- a mark that touches several blocks: those blocks, whole, and every block
  between the first and the last.

Comments whose scopes intersect (overlapping ranges in one block, or a block
shared when either is a run of whole blocks) are answered together, with one
proposal for the union of their scopes. Comments that do not intersect are
independent, even in the same block: ranges that only touch are not one passage.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import reduce

from groundscribe.document import Document, Piece, blocks, extract_pieces
from groundscribe.editing.snapshot import CommentView


@dataclass(frozen=True)
class Scope:
    """A passage of the article, by the position of its blocks in document order.

    A range has a ``span``, UTF-16 offsets ``(start, end)`` in the plain text of its
    one block (``first == last``). Without one the scope is the blocks from
    ``first`` to ``last``, whole.
    """

    first: int
    last: int
    span: tuple[int, int] | None = None

    @property
    def position(self) -> tuple[int, int]:
        """Where the scope begins: its first block, and the offset in it."""
        return self.first, 0 if self.span is None else self.span[0]


@dataclass(frozen=True)
class Group:
    """Comments answered together, and the passage they are about."""

    scope: Scope
    #: In document order.
    comments: tuple[CommentView, ...]


@dataclass(frozen=True)
class Plan:
    groups: tuple[Group, ...]
    #: Comments whose mark is not in the document.
    missing: tuple[CommentView, ...]


def intersects(left: Scope, right: Scope) -> bool:
    """Whether the scopes share text: a block, or for two ranges an overlap of characters."""
    if left.last < right.first or right.last < left.first:
        return False
    if left.span is not None and right.span is not None:
        return left.span[0] < right.span[1] and right.span[0] < left.span[1]
    return True


def union(left: Scope, right: Scope) -> Scope:
    """The smallest scope that holds both: a range when both are ranges of one block."""
    if left.span is not None and right.span is not None and left.first == right.first:
        span = (min(left.span[0], right.span[0]), max(left.span[1], right.span[1]))
        return Scope(left.first, left.first, span)
    return Scope(min(left.first, right.first), max(left.last, right.last))


def locate(document: Document, comments: Sequence[CommentView]) -> Plan:
    """Find each comment's scope in ``document`` and group the comments that intersect."""
    position = {block.id: number for number, block in enumerate(blocks(document))}
    pieces = extract_pieces(document, "comment")
    located: list[tuple[Scope, CommentView]] = []
    missing: list[CommentView] = []
    for comment in comments:
        scope = _scope_of(pieces.get(comment.id, ()), position)
        if scope is None:
            missing.append(comment)
        else:
            located.append((scope, comment))
    return Plan(_grouped(located), tuple(missing))


def scope_of_comments(document: Document, comment_ids: Iterable[str]) -> Scope | None:
    """The one scope that holds the comments' marks in ``document``, as :func:`locate` would give
    a group of them; ``None`` if the document holds none of the marks of any one of them."""
    position = {block.id: number for number, block in enumerate(blocks(document))}
    pieces = extract_pieces(document, "comment")
    found = [_scope_of(pieces.get(comment_id, ()), position) for comment_id in comment_ids]
    scopes = [scope for scope in found if scope is not None]
    if not scopes or len(scopes) != len(found):
        return None
    return reduce(union, scopes)


def _scope_of(pieces: Iterable[Piece], position: dict[str, int]) -> Scope | None:
    """The scope of the marked pieces, or ``None`` if the document holds none of them."""
    marked = [(position[piece.block_id], piece) for piece in pieces if piece.block_id in position]
    if not marked:
        return None
    first = min(number for number, _ in marked)
    last = max(number for number, _ in marked)
    if first != last:
        return Scope(first, last)
    return Scope(
        first,
        last,
        (min(piece.start for _, piece in marked), max(piece.end for _, piece in marked)),
    )


def _grouped(located: list[tuple[Scope, CommentView]]) -> tuple[Group, ...]:
    """Merge the scopes that intersect, a comment at a time, so a comment that bridges two
    groups joins them."""
    groups: list[tuple[Scope, list[tuple[Scope, CommentView]]]] = []
    for item in sorted(located, key=lambda found: (found[0].position, found[1].id)):
        touching = [group for group in groups if intersects(group[0], item[0])]
        members = [item, *(member for _, held in touching for member in held)]
        scope = reduce(union, (group[0] for group in touching), item[0])
        groups = [group for group in groups if group not in touching]
        groups.append((scope, members))
    return tuple(
        Group(scope, tuple(comment for _, comment in sorted(members, key=_by_place)))
        for scope, members in sorted(groups, key=lambda group: group[0].position)
    )


def _by_place(member: tuple[Scope, CommentView]) -> tuple[tuple[int, int], str]:
    return member[0].position, member[1].id


__all__ = ["Group", "Plan", "Scope", "intersects", "locate", "scope_of_comments", "union"]
