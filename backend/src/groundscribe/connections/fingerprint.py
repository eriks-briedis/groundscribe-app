"""Telling whether a test result belongs to a set of settings, without keeping the key."""

from __future__ import annotations

import hashlib
import json

from groundscribe.connections.settings_form import Endpoint


def fingerprint(endpoint: Endpoint) -> str:
    """A digest of the API type, the address, the model and the key.

    The key enters as its own digest, so a stored fingerprint cannot be turned
    back into it. Two settings have the same fingerprint exactly when a test of
    one is a test of the other.
    """
    key = hashlib.sha256(endpoint.api_key.encode()).hexdigest() if endpoint.api_key else ""
    parts = [endpoint.api_type.value, endpoint.base_url, endpoint.model, key]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


__all__ = ["fingerprint"]
