"""What a sentence is, and a paragraph, and a word — agreed once.

Here for claim checking, which is the next feature to be built and is not in
the application yet: a draft is split into sentences so that each factual claim
can be checked against the supplied sources and marked where it stands in the
text. Nothing else in the package uses this module until then.

Everything that counts prose has to count it the same way: a figure derived by
one splitter and compared against another describes nothing. A leaf module that
imports nothing from the package, so anything may depend on it.
"""

from __future__ import annotations

import re

#: Where one sentence ends and the next begins.
#:
#: The second branch handles a sentence quoted whole, which keeps its full stop
#: *inside* the closing quote; a lookbehind for ``[.!?]`` alone would find the
#: quote mark instead and count two sentences as one.
#:
#: The curly single quote is deliberate and RUF001 is wrong about it here: this
#: is a set of closing quote marks, so the straight apostrophe it is "ambiguous"
#: with is in the class beside it on purpose.
_SENTENCE = re.compile(r"(?<=[.!?])\s+|(?<=[.!?][”\"'’)\]])\s+")  # noqa: RUF001

#: A fenced code block, non-greedy so two blocks are two matches.
_FENCED = re.compile(r"```.*?```", re.S)

#: Inline code spans.
_INLINE_CODE = re.compile(r"`[^`\n]+`")

#: A Markdown heading line, matched whole so it can be removed.
_HEADING_LINE = re.compile(r"^#{1,6} .*$", re.M)

#: An HTML comment: prose to the splitter and not to a reader.
_COMMENT = re.compile(r"<!--.*?-->", re.S)

#: A blank line, which is where one paragraph ends.
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")

#: What a Markdown block that is not a prose paragraph opens with: a heading, a
#: table row, a quote, a list item.
_NOT_A_PARAGRAPH = "#|>-*"


def without_code(body: str) -> str:
    """``body`` with fenced code blocks removed.

    Code is not prose and must not be measured as though it were. Inline spans
    survive, because a name in backticks is something a reader reads.
    """
    return _FENCED.sub("", body)


def prose_only(body: str) -> str:
    """``body`` with code removed, fenced and inline both."""
    return _INLINE_CODE.sub(" ", without_code(body))


def readable(body: str) -> str:
    """The sentences a reader actually reads: no code, no comments, no headings.

    Headings come out because they are labels rather than prose: left in, each
    would count as a very short sentence.
    """
    return _HEADING_LINE.sub("", _COMMENT.sub("", prose_only(body)))


def sentences(prose: str) -> list[str]:
    """``prose`` split into sentences, blanks dropped."""
    return [sentence.strip() for sentence in _SENTENCE.split(prose) if sentence.strip()]


def paragraphs(prose: str) -> list[str]:
    """The prose paragraphs in ``prose``: headings, tables, quotes and lists dropped.

    A list is a paragraph to Markdown and is not one to a reader. The distinction
    is by opening character, which is crude and is what the format gives us.
    """
    found = [block.strip() for block in _PARAGRAPH_BREAK.split(prose) if block.strip()]
    return [block for block in found if block[0] not in _NOT_A_PARAGRAPH]


def word_counts(found: list[str]) -> list[int]:
    """How many words each of ``found`` holds.

    ``str.split`` rather than a word pattern, deliberately: a hyphenated compound
    is one word to a reader.
    """
    return [len(item.split()) for item in found]


__all__ = [
    "paragraphs",
    "prose_only",
    "readable",
    "sentences",
    "without_code",
    "word_counts",
]
