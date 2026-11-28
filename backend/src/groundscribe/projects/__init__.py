"""Projects: one article each, with every version of its document.

A project belongs to one user. Its document is saved as a line of revisions
that is only ever added to: restoring an old revision appends a new one.
"""

from __future__ import annotations
