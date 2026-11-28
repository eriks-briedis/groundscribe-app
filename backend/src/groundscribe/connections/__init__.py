"""Model connections: the endpoint, key and model a user brings.

One per user, stored with the key encrypted. Saving never contacts the
endpoint; testing does, and what a test found is attached to the settings it
was run for. The model layer (:mod:`groundscribe.llm`) does the calling.
"""

from __future__ import annotations
