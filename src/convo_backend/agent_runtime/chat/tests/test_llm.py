"""
Tests for chat LLM adapter helpers.

These tests verify:
- ChatMessage -> provider-friendly chat history mapping
- assistant/participant role conversion
- empty history handling
- provider call plumbing for generate_assistant_reply()

No real API calls should be made.
"""

from __future__ import annotations

from typing import Any

import pytest

from convo_backend.agent_runtime.chat.llm import (
    build_llm_history,
    generate_assistant_reply,
)
from convo_backend.agent_runtime.chat.models import ChatMessage


def test_build_llm_history_maps_roles_correctly() -> None:
    """
    participant -> user
    assistant   -> assistant

    Messages should be converted into standard chat-completions style format.
    """
    messages = [
        ChatMessage(
            role="assistant",
            content="Tell me about the last time you used a travel booking product.",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        ChatMessage(
            role="participant",
            content="I used it last week when booking a flight.",
            timestamp=1710000001.0,
            meta={},
        ),
    ]

    result = build_llm_history(messages)

    assert result == [
        {
            "role": "assistant",
            "content": "Tell me about the last time you used a travel booking product.",
        },
        {
            "role": "user",
            "content": "I used it last week when booking a flight.",
        },
    ]


def test_build_llm_history_keeps_system_role_if_present() -> None:
    """
    If the internal message role is 'system', it should remain 'system'.
    """
    messages = [
        ChatMessage(
            role="system",
            content="You are Convo.",
            timestamp=1710000000.0,
            meta={},
        ),
        ChatMessage(
            role="assistant",
            content="Hello.",
            timestamp=1710000001.0,
            meta={},
        ),
        ChatMessage(
            role="participant",
            content="Hi.",
            timestamp=1710000002.0,
            meta={},
        ),
    ]

    result = build_llm_history(messages)

    assert result == [
        {"role": "system", "content": "You are Convo."},
        {"role": "assistant", "content": "Hello."},
        {"role": "user", "content": "Hi."},
    ]


def test_build_llm_history_returns_empty_list_for_empty_messages() -> None:
    """
    Empty input history should serialize to an empty provider history.
    """
    assert build_llm_history([]) == []


@pytest.mark.asyncio
async def test_generate_assistant_reply_calls_provider_with_expected_payload(
    monkeypatch,
) -> None:
    """
    generate_assistant_reply() should:
    - build LLM history from ChatMessage objects
    - prepend the system instructions
    - call the shared text provider
    - return the assistant text content
    """
    captured: dict[str, Any] = {}

    class FakeProvider:
        async def generate_text(self, **kwargs):
            captured.update(kwargs)
            return "This is the assistant reply."

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_temperature",
        lambda: 0.3,
    )
    monkeypatch.setenv("CHAT_INTERVIEW_MODEL", "gpt-test-model")

    messages = [
        ChatMessage(
            role="assistant",
            content="Question one",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        ChatMessage(
            role="participant",
            content="My answer",
            timestamp=1710000001.0,
            meta={},
        ),
    ]

    reply = await generate_assistant_reply(
        instructions="You are a helpful interviewer.",
        messages=messages,
        max_tokens=123,
    )

    assert reply == "This is the assistant reply."
    assert captured["model"] == "gpt-test-model"
    assert captured["temperature"] == 0.3
    assert captured["max_tokens"] == 123

    sent_messages = captured["messages"]
    assert sent_messages[0] == {
        "role": "system",
        "content": "You are a helpful interviewer.",
    }
    assert sent_messages[1:] == [
        {"role": "assistant", "content": "Question one"},
        {"role": "user", "content": "My answer"},
    ]


@pytest.mark.asyncio
async def test_generate_assistant_reply_uses_default_model_when_env_missing(
    monkeypatch,
) -> None:
    """
    If CHAT_INTERVIEW_MODEL is not set, the helper should use the default
    configured model path, which currently falls back to gpt-4o-mini.
    """
    captured: dict[str, Any] = {}

    class FakeProvider:
        async def generate_text(self, **kwargs):
            captured.update(kwargs)
            return "ok"

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_temperature",
        lambda: 0.3,
    )
    monkeypatch.delenv("CHAT_INTERVIEW_MODEL", raising=False)
    monkeypatch.delenv("CHAT_MODEL", raising=False)

    reply = await generate_assistant_reply(
        instructions="Test instructions",
        messages=[],
    )

    assert reply == "ok"
    assert captured["model"] == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_generate_assistant_reply_uses_default_model_when_override_is_empty_string(
    monkeypatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeProvider:
        async def generate_text(self, **kwargs):
            captured.update(kwargs)
            return "ok"

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_temperature",
        lambda: 0.3,
    )
    monkeypatch.setenv("CHAT_INTERVIEW_MODEL", "gpt-env-model")

    reply = await generate_assistant_reply(
        instructions="Test instructions",
        messages=[],
        model="",
    )

    assert reply == "ok"
    assert captured["model"] == "gpt-env-model"


@pytest.mark.asyncio
async def test_generate_assistant_reply_uses_default_model_when_override_is_whitespace(
    monkeypatch,
) -> None:
    captured: dict[str, Any] = {}

    class FakeProvider:
        async def generate_text(self, **kwargs):
            captured.update(kwargs)
            return "ok"

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_temperature",
        lambda: 0.3,
    )
    monkeypatch.setenv("CHAT_INTERVIEW_MODEL", "gpt-env-model")

    reply = await generate_assistant_reply(
        instructions="Test instructions",
        messages=[],
        model="   ",
    )

    assert reply == "ok"
    assert captured["model"] == "gpt-env-model"


@pytest.mark.asyncio
async def test_generate_assistant_reply_propagates_provider_error(monkeypatch) -> None:
    """
    If the provider layer fails, the helper should not silently swallow that error.
    """

    class FakeProvider:
        async def generate_text(self, **kwargs):
            raise RuntimeError("provider failed")

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )

    with pytest.raises(RuntimeError, match="provider failed"):
        await generate_assistant_reply(
            instructions="Test instructions",
            messages=[],
        )


@pytest.mark.asyncio
async def test_generate_assistant_reply_passes_empty_history_correctly(
    monkeypatch,
) -> None:
    """
    With no prior messages, the request should still include the system message only.
    """
    captured: dict[str, Any] = {}

    class FakeProvider:
        async def generate_text(self, **kwargs):
            captured.update(kwargs)
            return "hello"

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_text_provider",
        lambda: FakeProvider(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.get_chat_temperature",
        lambda: 0.3,
    )

    reply = await generate_assistant_reply(
        instructions="Only system instructions",
        messages=[],
    )

    assert reply == "hello"
    assert captured["messages"] == [
        {"role": "system", "content": "Only system instructions"}
    ]
