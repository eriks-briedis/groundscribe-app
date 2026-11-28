"""Building a client from what a person entered."""

from __future__ import annotations

import pytest

from groundscribe.llm import (
    ApiType,
    EndpointPolicy,
    EndpointValidationError,
    LLMClient,
    build_client,
)
from groundscribe.llm.adapters import AnthropicClient, OllamaClient, OpenAIClient
from groundscribe.llm.capabilities import ModelLister
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV

KEY = "sk-test-0123456789abcdef"


@pytest.mark.parametrize(
    ("api_type", "base_url", "expected"),
    [
        (ApiType.OPENAI_COMPATIBLE, "https://api.example.com/v1", OpenAIClient),
        ("openai_compatible", "https://api.example.com/v1", OpenAIClient),
        (ApiType.ANTHROPIC, "https://api.example.com", AnthropicClient),
        ("anthropic", "https://api.example.com", AnthropicClient),
        (ApiType.OLLAMA, "http://localhost:11434", OllamaClient),
        ("ollama", "http://localhost:11434", OllamaClient),
    ],
)
def test_each_api_type_builds_its_own_client(
    api_type: ApiType | str, base_url: str, expected: type
) -> None:
    client = build_client(api_type, base_url=base_url, model=" example-model ", api_key=KEY)

    assert isinstance(client, expected)
    assert isinstance(client, LLMClient)
    assert isinstance(client, ModelLister)
    assert client.metadata.model == "example-model"


def test_every_api_type_has_a_label_and_a_base_url_hint() -> None:
    for api_type in ApiType:
        assert api_type.label
        assert api_type.base_url_hint.startswith("http")
    assert ApiType.OPENAI_COMPATIBLE.base_url_hint.endswith("/v1")


@pytest.mark.parametrize("api_key", [None, "", "   "])
def test_a_missing_key_means_no_key(api_key: str | None) -> None:
    client = build_client("openai_compatible", base_url="https://api.example.com/v1", model="m")

    assert isinstance(client, OpenAIClient)
    assert "authorization" not in client._headers()
    assert isinstance(
        build_client(
            "openai_compatible", base_url="https://api.example.com/v1", model="m", api_key=api_key
        ),
        OpenAIClient,
    )


@pytest.mark.parametrize(
    ("overrides", "says"),
    [
        ({"api_type": "bedrock"}, "Unknown API type"),
        ({"base_url": ""}, "Enter the base URL"),
        ({"base_url": "ftp://api.example.com"}, "http:// or https://"),
        ({"base_url": "https://user:pw@api.example.com/v1"}, "user name or password"),
        ({"model": "  "}, "Enter the model identifier"),
        ({"model": "bad\nmodel"}, "model identifier contains"),
        ({"api_key": "sk-test\nx-injected: 1"}, "API key contains"),
        ({"base_url": "https://api.example.com/v1\r\nx-injected: 1"}, "base URL contains"),
        ({"base_url": "https://api.exa mple.com/v1"}, "base URL contains"),
        ({"base_url": "https://[::1/v1"}, "not a valid URL"),
        ({"api_key": "sk-tést"}, "API key contains"),
        ({"timeout": 0}, "positive number"),
        ({"timeout": float("nan")}, "positive number"),
    ],
)
def test_bad_input_is_refused_in_words(overrides: dict[str, object], says: str) -> None:
    settings: dict[str, object] = {
        "api_type": "openai_compatible",
        "base_url": "https://api.example.com/v1",
        "model": "example-model",
        "api_key": KEY,
        "timeout": 30.0,
    } | overrides
    api_type = settings.pop("api_type")

    with pytest.raises(EndpointValidationError, match=says) as raised:
        build_client(api_type, **settings)  # type: ignore[arg-type]

    assert KEY not in str(raised.value)
    assert "x-injected" not in str(raised.value)


def test_nothing_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-from-the-environment")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example.com")

    client = build_client("anthropic", base_url="https://api.example.com", model="m")

    assert isinstance(client, AnthropicClient)
    assert client._base_url == "https://api.example.com"
    assert "x-api-key" not in client._headers()


# ---------------------------------------------------------------- where a connection may point


@pytest.mark.parametrize("api_type", list(ApiType))
@pytest.mark.parametrize(
    "base_url", ["http://localhost:11434", "http://192.168.1.20:8080", "http://[::1]:11434"]
)
def test_under_the_public_policy_a_local_address_builds_no_client(
    api_type: ApiType, base_url: str
) -> None:
    with pytest.raises(EndpointValidationError, match="public internet"):
        build_client(api_type, base_url=base_url, model="m", endpoints=EndpointPolicy.PUBLIC)


def test_under_the_public_policy_a_public_address_builds_a_client() -> None:
    client = build_client(
        "openai_compatible",
        base_url="https://93.184.216.34/v1",
        model="m",
        endpoints=EndpointPolicy.PUBLIC,
    )

    assert isinstance(client, OpenAIClient)


def test_a_local_address_is_allowed_when_nothing_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MODEL_ENDPOINTS_ENV, raising=False)

    assert isinstance(
        build_client("ollama", base_url="http://localhost:11434", model="m"), OllamaClient
    )
    assert isinstance(
        build_client("ollama", base_url="http://10.0.0.5:11434", model="m"), OllamaClient
    )


def test_the_installations_setting_is_the_policy_unless_a_caller_names_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    with pytest.raises(EndpointValidationError, match="public internet"):
        build_client("ollama", base_url="http://localhost:11434", model="m")
    assert isinstance(
        build_client(
            "ollama", base_url="http://localhost:11434", model="m", endpoints=EndpointPolicy.ANY
        ),
        OllamaClient,
    )


def test_a_base_url_that_is_not_a_url_is_refused_before_any_name_is_looked_up() -> None:
    with pytest.raises(EndpointValidationError, match="http:// or https://"):
        build_client(
            "ollama", base_url="ftp://example.com", model="m", endpoints=EndpointPolicy.PUBLIC
        )
