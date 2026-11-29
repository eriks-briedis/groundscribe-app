"""What a check reads, sends and may produce, in one place."""

from __future__ import annotations

from datetime import timedelta

#: Text blocks sent to the model in one call to find assertions.
DETECT_BLOCKS_PER_CALL = 12
DETECT_CHARS_PER_CALL = 6000

#: A block with fewer words than this holds no assertion worth a call.
MIN_BLOCK_WORDS = 4

#: A detected passage with fewer words than this is not a claim.
MIN_QUOTE_WORDS = 3

MAX_NEW_CLAIMS_PER_CHECK = 60

#: Passages found by word match for each claim, and the most one claim is judged against.
CANDIDATES_PER_CLAIM = 5
MAX_CANDIDATES = 8

CLAIMS_PER_CALL = 6
VERDICT_CHARS_PER_CALL = 12000
MAX_PASSAGE_CHARS = 2000

#: How long a proposal waits for the web app to place its mark.
PENDING_TTL = timedelta(minutes=30)

MAX_CHECKS_PER_MINUTE = 6
MAX_CLAIM_IDS = 200

#: Bounds the model's answer is held to.
MAX_DETECTED_QUOTE_CHARS = 600
MAX_REASON_CHARS = 400
