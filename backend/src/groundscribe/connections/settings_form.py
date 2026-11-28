"""Checking what a person typed into the connection form.

Every refusal is an :class:`~groundscribe.accounts.errors.InvalidInput` naming
the field it is about, in a sentence the person can act on. The rules of the
address and the key are the model layer's own: a value passes here exactly
when :func:`~groundscribe.llm.factory.build_client` would accept it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from groundscribe.accounts.errors import InvalidInput
from groundscribe.llm.endpoint import (
    EndpointPolicy,
    EndpointValidationError,
    check_endpoint_allowed,
    validate_api_key,
    validate_base_url,
)
from groundscribe.llm.factory import ApiType, build_client

MAX_NAME_LENGTH: Final = 80
MAX_BASE_URL_LENGTH: Final = 500
MAX_MODEL_LENGTH: Final = 200


@dataclass(frozen=True)
class Endpoint:
    """Where a model is reached and with what: all a test needs.

    ``api_key`` is ``""`` for an endpoint that needs none.
    """

    api_type: ApiType
    base_url: str
    model: str
    api_key: str


def check_name(raw: str) -> str:
    """The connection's name: trimmed, 1 to 80 characters, no control characters."""
    name = raw.strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise InvalidInput(
            f"The name must be 1 to {MAX_NAME_LENGTH} characters long.", field="name"
        )
    if not name.isprintable():
        raise InvalidInput("The name contains characters it cannot have.", field="name")
    return name


def check_endpoint(
    *,
    api_type: str,
    base_url: str,
    api_key: str | None,
    model: str,
    policy: EndpointPolicy | None = None,
) -> Endpoint:
    """The endpoint as it will be called, or the refusal for the first field that fails.

    ``policy`` is where the installation lets a connection point; the
    installation's setting unless a caller says otherwise. Under ``public`` the
    host name is resolved, which blocks: call this from a thread.
    """
    dialect = _api_type(api_type)
    key = _api_key(api_key)
    name = _model(model)
    url = _base_url(
        dialect, base_url, name, key, EndpointPolicy.from_env() if policy is None else policy
    )
    return Endpoint(api_type=dialect, base_url=url, model=name, api_key=key)


def _api_type(value: str) -> ApiType:
    try:
        return ApiType(value)
    except ValueError:
        known = ", ".join(member.value for member in ApiType)
        raise InvalidInput(f"Unknown API type. Choose one of: {known}.", field="api_type") from None


def _api_key(value: str | None) -> str:
    try:
        return validate_api_key(value)
    except EndpointValidationError as refusal:
        raise InvalidInput(str(refusal), field="api_key") from None


def _model(raw: str) -> str:
    name = raw.strip()
    if not name or len(name) > MAX_MODEL_LENGTH:
        raise InvalidInput(
            f"The model identifier must be 1 to {MAX_MODEL_LENGTH} characters long.", field="model"
        )
    if not name.isprintable():
        raise InvalidInput(
            "The model identifier contains characters it cannot have.", field="model"
        )
    return name


def _base_url(dialect: ApiType, raw: str, model: str, key: str, policy: EndpointPolicy) -> str:
    try:
        url = validate_base_url(raw)
        if len(url) > MAX_BASE_URL_LENGTH:
            raise EndpointValidationError(
                f"The base URL can be up to {MAX_BASE_URL_LENGTH} characters long."
            )
        # Only the client knows which request path it appends itself, so it is
        # the one to say that a URL already ends in it. The policy is applied
        # once, below.
        build_client(dialect, base_url=url, model=model, api_key=key, endpoints=EndpointPolicy.ANY)
        check_endpoint_allowed(url, policy)
    except EndpointValidationError as refusal:
        raise InvalidInput(str(refusal), field="base_url") from None
    return url


__all__ = [
    "MAX_BASE_URL_LENGTH",
    "MAX_MODEL_LENGTH",
    "MAX_NAME_LENGTH",
    "Endpoint",
    "check_endpoint",
    "check_name",
]
