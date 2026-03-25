"""
Tests for the shared LLM provider registry.

Why these tests exist
---------------------
provider_registry.py is now the central resolution layer for text-capable
providers used by:
- chat generation
- memory summarization
- sentiment analysis
- translation

These tests verify:
- each capability resolves through the registry
- registry uses the configured provider name
- unsupported providers fail loudly
- feature code can depend on the abstraction instead of vendor-specific wiring
"""

from __future__ import annotations

import pytest

from convo_backend.llm import provider_registry


class DummyProvider:
    """
    Minimal fake provider used to verify registry resolution paths.
    """
    async def generate_text(self, **kwargs):
        return "ok"


def test_get_chat_text_provider_resolves_configured_provider(monkeypatch) -> None:
    """
    Chat provider lookup should delegate to the shared resolver with the
    provider returned by get_chat_provider().
    """
    captured: dict[str, str] = {}

    def fake_resolve(provider_name: str):
        captured["provider_name"] = provider_name
        return DummyProvider()

    monkeypatch.setattr(
        provider_registry,
        "get_chat_provider",
        lambda: "openai",
    )
    monkeypatch.setattr(
        provider_registry,
        "_resolve_text_provider",
        fake_resolve,
    )

    provider = provider_registry.get_chat_text_provider()

    assert isinstance(provider, DummyProvider)
    assert captured["provider_name"] == "openai"


def test_get_memory_text_provider_resolves_configured_provider(monkeypatch) -> None:
    """
    Memory summarization provider lookup should delegate to the shared resolver.
    """
    captured: dict[str, str] = {}

    def fake_resolve(provider_name: str):
        captured["provider_name"] = provider_name
        return DummyProvider()

    monkeypatch.setattr(
        provider_registry,
        "get_memory_summarization_provider",
        lambda: "openai",
    )
    
    monkeypatch.setattr(
        provider_registry,
        "_resolve_text_provider",
        fake_resolve,
    )

    provider = provider_registry.get_memory_text_provider()

    assert isinstance(provider, DummyProvider)
    assert captured["provider_name"] == "openai"


def test_get_sentiment_text_provider_resolves_configured_provider(monkeypatch) -> None:
    """
    Sentiment provider lookup should delegate to the shared resolver.
    """
    captured: dict[str, str] = {}

    def fake_resolve(provider_name: str):
        captured["provider_name"] = provider_name
        return DummyProvider()

    monkeypatch.setattr(
        provider_registry,
        "get_sentiment_provider",
        lambda: "openai",
    )
    monkeypatch.setattr(
        provider_registry,
        "_resolve_text_provider",
        fake_resolve,
    )

    provider = provider_registry.get_sentiment_text_provider()

    assert isinstance(provider, DummyProvider)
    assert captured["provider_name"] == "openai"


def test_get_translation_text_provider_resolves_configured_provider(monkeypatch) -> None:
    """
    Translation provider lookup should delegate to the shared resolver.
    """
    captured: dict[str, str] = {}

    def fake_resolve(provider_name: str):
        captured["provider_name"] = provider_name
        return DummyProvider()

    monkeypatch.setattr(
        provider_registry,
        "get_translation_provider",
        lambda: "openai",
    )
    monkeypatch.setattr(
        provider_registry,
        "_resolve_text_provider",
        fake_resolve,
    )

    provider = provider_registry.get_translation_text_provider()

    assert isinstance(provider, DummyProvider)
    assert captured["provider_name"] == "openai"


def test_resolve_text_provider_returns_openai_provider(monkeypatch) -> None:
    """
    The internal resolver should instantiate OpenAITextProvider when configured
    with provider_name='openai'.
    """
    class FakeOpenAIProvider:
        pass

    monkeypatch.setattr(
        provider_registry,
        "OpenAITextProvider",
        FakeOpenAIProvider,
    )

    provider = provider_registry._resolve_text_provider("openai")

    assert isinstance(provider, FakeOpenAIProvider)


def test_resolve_text_provider_normalizes_whitespace_and_case(monkeypatch) -> None:
    """
    Resolver should normalize provider names before matching.
    """
    class FakeOpenAIProvider:
        pass

    monkeypatch.setattr(
        provider_registry,
        "OpenAITextProvider",
        FakeOpenAIProvider,
    )

    provider = provider_registry._resolve_text_provider("  OpenAI  ")

    assert isinstance(provider, FakeOpenAIProvider)


def test_resolve_text_provider_raises_for_unsupported_provider() -> None:
    """
    Unsupported providers must fail loudly so misconfiguration is visible.
    """
    with pytest.raises(RuntimeError, match="Unsupported LLM provider"):
        provider_registry._resolve_text_provider("anthropic")


def test_resolve_text_provider_raises_for_blank_provider() -> None:
    """
    Blank provider names should also be treated as invalid when passed directly
    into the resolver.
    """
    with pytest.raises(RuntimeError, match="Unsupported LLM provider"):
        provider_registry._resolve_text_provider("")


def test_registry_returns_provider_with_generate_text_contract(monkeypatch) -> None:
    """
    Sanity check that the resolved provider exposes the method feature modules
    expect to call.
    """
    monkeypatch.setattr(
        provider_registry,
        "get_chat_provider",
        lambda: "openai",
    )
    monkeypatch.setattr(
        provider_registry,
        "_resolve_text_provider",
        lambda provider_name: DummyProvider(),
    )

    provider = provider_registry.get_chat_text_provider()

    assert hasattr(provider, "generate_text")
    assert callable(provider.generate_text)