"""
Tests for the shared OpenAI text provider.

These tests verify:
- missing API key failure
- successful generate_text(...)
- empty choices handling
- empty content handling

No real network calls should be made.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from convo_backend.llm.providers.openai_text_provider import OpenAITextProvider


@pytest.mark.asyncio
async def test_generate_text_raises_when_api_key_missing(monkeypatch) -> None:
    """
    Provider should fail clearly when OPENAI_API_KEY is not configured.
    """
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    provider = OpenAITextProvider()

    with pytest.raises(RuntimeError, match="OPENAI_API_KEY is not set"):
        await provider.generate_text(
            messages=[{"role": "user", "content": "Hello"}],
            model="gpt-4o-mini",
            max_tokens=50,
            temperature=0.2,
        )


@pytest.mark.asyncio
async def test_generate_text_returns_content_on_success(monkeypatch) -> None:
    """
    Provider should return stripped assistant content on a successful response.
    """
    captured: dict = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content="  successful response  ")
                    )
                ]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.api_key = api_key
            self.chat = FakeChat()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "convo_backend.llm.providers.openai_text_provider.openai.AsyncOpenAI",
        FakeClient,
    )

    provider = OpenAITextProvider()

    result = await provider.generate_text(
        messages=[
            {"role": "system", "content": "You are helpful."},
            {"role": "user", "content": "Say hello."},
        ],
        model="gpt-4o-mini",
        max_tokens=80,
        temperature=0.3,
    )

    assert result == "successful response"
    assert captured["model"] == "gpt-4o-mini"
    assert captured["messages"] == [
        {"role": "system", "content": "You are helpful."},
        {"role": "user", "content": "Say hello."},
    ]
    assert captured["max_tokens"] == 80
    assert captured["temperature"] == 0.3


@pytest.mark.asyncio
async def test_generate_text_raises_when_choices_empty(monkeypatch) -> None:
    """
    Provider should raise when the API returns no choices.
    """
    class FakeCompletions:
        async def create(self, **kwargs):
            return SimpleNamespace(choices=[])

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.chat = FakeChat()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "convo_backend.llm.providers.openai_text_provider.openai.AsyncOpenAI",
        FakeClient,
    )

    provider = OpenAITextProvider()

    with pytest.raises(RuntimeError, match="returned no choices"):
        await provider.generate_text(
            messages=[{"role": "user", "content": "Hello"}],
            model="gpt-4o-mini",
            max_tokens=50,
            temperature=0.2,
        )


@pytest.mark.asyncio
async def test_generate_text_raises_when_content_empty(monkeypatch) -> None:
    """
    Provider should raise when the API returns an empty assistant message.
    """
    class FakeCompletions:
        async def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="   "))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.chat = FakeChat()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "convo_backend.llm.providers.openai_text_provider.openai.AsyncOpenAI",
        FakeClient,
    )

    provider = OpenAITextProvider()

    with pytest.raises(RuntimeError, match="returned empty content"):
        await provider.generate_text(
            messages=[{"role": "user", "content": "Hello"}],
            model="gpt-4o-mini",
            max_tokens=50,
            temperature=0.2,
        )


@pytest.mark.asyncio
async def test_generate_text_passes_response_format(monkeypatch) -> None:
    captured = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.chat = FakeChat()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "convo_backend.llm.providers.openai_text_provider.openai.AsyncOpenAI",
        FakeClient,
    )

    provider = OpenAITextProvider()

    await provider.generate_text(
        messages=[{"role": "user", "content": "Hello"}],
        model="gpt-4o-mini",
        max_tokens=10,
        temperature=0.2,
        response_format={"type": "json_object"},
    )

    assert captured["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_generate_text_uses_instance_scoped_client_cache(monkeypatch) -> None:
    """
    Provider instances should not share global client state, while each instance
    still reuses its own client across calls.
    """
    create_calls = 0

    class FakeCompletions:
        async def create(self, **_kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            nonlocal create_calls
            create_calls += 1
            self.api_key = api_key
            self.chat = FakeChat()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(
        "convo_backend.llm.providers.openai_text_provider.openai.AsyncOpenAI",
        FakeClient,
    )

    provider_a = OpenAITextProvider()
    provider_b = OpenAITextProvider()

    await provider_a.generate_text(
        messages=[{"role": "user", "content": "hi"}],
        model="gpt-4o-mini",
        max_tokens=10,
    )
    await provider_a.generate_text(
        messages=[{"role": "user", "content": "again"}],
        model="gpt-4o-mini",
        max_tokens=10,
    )
    await provider_b.generate_text(
        messages=[{"role": "user", "content": "hi from b"}],
        model="gpt-4o-mini",
        max_tokens=10,
    )

    assert create_calls == 2
