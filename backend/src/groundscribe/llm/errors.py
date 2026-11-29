"""Provider-neutral LLM failures.

Adapters translate whatever their transport raises into these, so "we were rate
limited" means the same thing in a record whoever produced it, and the repair
ladder does not have to know any provider's taxonomy.

Only transport failures are errors. A provider that answered badly did answer;
that is handled by the repair ladder rather than here.
"""

from __future__ import annotations

from typing import ClassVar, Literal

#: Why a call never reached the provider.
NetworkFailure = Literal["connect", "dns", "tls", "other"]


class LLMError(Exception):
    """Base class for every failure surfaced by an LLM client.

    ``retryable`` says whether sending the same request again could plausibly
    end differently. It is a property of the *kind* of failure, so it lives on
    the class: an overloaded backend answers differently a moment later, and a
    rejected key is rejected identically forever.
    """

    retryable: ClassVar[bool] = True


class LLMNetworkError(LLMError):
    """The call did not reach the provider (DNS, connection, TLS).

    ``reason`` keeps the three apart, because a person fixes each one somewhere
    different: a host name, a server that is not running, a certificate.
    """

    def __init__(self, message: str, *, reason: NetworkFailure = "other") -> None:
        super().__init__(message)
        self.reason: NetworkFailure = reason


class LLMTimeoutError(LLMError):
    """The provider did not answer within the configured timeout.

    Distinct from a network failure: the request may well have been executed,
    which matters when deciding whether retrying is safe.
    """


class LLMRateLimitError(LLMError):
    """The provider refused the call because of a rate or quota limit.

    ``retry_after`` is the provider's own figure in seconds, when it named one.
    """

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMProviderError(LLMError):
    """The provider answered with an error (5xx, invalid request, overload).

    ``status_code`` is the HTTP status behind it, when there was one.
    """

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LLMInvalidRequestError(LLMProviderError):
    """The provider refused the request as sent (400, 422, and their kin).

    Never retried: the same request is refused the same way every time, and
    sending it again only spends the wait.
    """

    retryable: ClassVar[bool] = False


class LLMAuthenticationError(LLMInvalidRequestError):
    """The provider rejected the key, or the key may not do this (401, 403).

    Never retried: the same key is rejected the same way every time.
    """


class LLMNotFoundError(LLMInvalidRequestError):
    """The provider has nothing at the address called (404).

    Almost always a base URL that is one path segment off. Never retried.
    """


class LLMModelNotFoundError(LLMNotFoundError):
    """The endpoint answered, and does not know the model that was named."""


class LLMSchemaRejected(LLMInvalidRequestError):
    """The provider refused the *schema*, before it ever read the prompt.

    A provider error by status, and the opposite of one in kind: an overloaded
    backend answers differently a second later, and a schema it cannot accept is
    refused identically forever. So this is never retried.

    A subclass rather than a sibling, so it is still recorded as a provider
    error; only what happens next differs.
    """


class LLMContextOverflow(LLMError):
    """The prompt filled the model's context window, so the model read only part of it.

    The answer it gave is about material it was not shown. Never retried: the
    same prompt fills the same window every time.
    """

    retryable: ClassVar[bool] = False

    def __init__(self) -> None:
        super().__init__("The prompt did not fit the model's context window.")


class ModelListUnavailable(LLMError):
    """The endpoint does not offer a list of its models.

    Listing is optional by specification, so this is an ordinary answer rather
    than a fault: the model identifier is typed by hand instead.
    """

    retryable: ClassVar[bool] = False
