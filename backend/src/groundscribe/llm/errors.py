"""Provider-neutral LLM failures.

Adapters translate whatever their transport raises into these, so "we were rate
limited" means the same thing in a record whoever produced it, and the repair
ladder does not have to know any provider's taxonomy.

Only transport failures are errors. A provider that answered badly did answer;
that is handled by the repair ladder rather than here.
"""

from __future__ import annotations


class LLMError(Exception):
    """Base class for every failure surfaced by an LLM client."""


class LLMNetworkError(LLMError):
    """The call did not reach the provider (DNS, connection, TLS)."""


class LLMTimeoutError(LLMError):
    """The provider did not answer within the configured timeout.

    Distinct from a network failure: the request may well have been executed,
    which matters when deciding whether retrying is safe.
    """


class LLMRateLimitError(LLMError):
    """The provider refused the call because of a rate or quota limit."""


class LLMProviderError(LLMError):
    """The provider answered with an error (5xx, invalid request, overload)."""


class LLMSchemaRejected(LLMProviderError):
    """The provider refused the *schema*, before it ever read the prompt.

    A provider error by status, and the opposite of one in kind: an overloaded
    backend answers differently a second later, and a schema it cannot accept is
    refused identically forever. So this is never retried.

    A subclass rather than a sibling, so it is still recorded as a provider
    error; only what happens next differs.
    """
