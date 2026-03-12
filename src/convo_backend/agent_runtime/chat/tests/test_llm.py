"""
Tests for chat LLM adapter helpers.

These tests verify:
- ChatMessage -> OpenAI chat history mapping
- assistant/participant role conversion
- empty history handling
- completion call plumbing for generate_assistant_reply()

No real API calls should be made.
"""

from __future__ import annotations

from types import SimpleNamespace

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

    Messages should be converted into standard chat-completions format.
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
    Empty input history should serialize to an empty OpenAI history.
    """
    assert build_llm_history([]) == []


@pytest.mark.asyncio
async def test_generate_assistant_reply_calls_openai_with_expected_payload(monkeypatch) -> None:
    """
    generate_assistant_reply() should:
    - build LLM history from ChatMessage objects
    - prepend the system instructions
    - return the assistant text content from the API response
    """
    captured = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(
                            content="This is the assistant reply."
                        )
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

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.openai.AsyncOpenAI",
        FakeClient,
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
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
async def test_generate_assistant_reply_uses_default_model_when_env_missing(monkeypatch) -> None:
    """
    If CHAT_INTERVIEW_MODEL is not set, the function should use its default model argument.
    """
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

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.openai.AsyncOpenAI",
        FakeClient,
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("CHAT_INTERVIEW_MODEL", raising=False)

    reply = await generate_assistant_reply(
        instructions="Test instructions",
        messages=[],
    )

    assert reply == "ok"
    assert captured["model"] == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_generate_assistant_reply_raises_when_message_content_missing(monkeypatch) -> None:
    """
    If the completion returns no usable content, the helper should raise rather than
    silently returning an invalid value.
    """
    class FakeCompletions:
        async def create(self, **kwargs):
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=None))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.chat = FakeChat()

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.openai.AsyncOpenAI",
        FakeClient,
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    with pytest.raises(RuntimeError):
        await generate_assistant_reply(
            instructions="Test instructions",
            messages=[],
        )


@pytest.mark.asyncio
async def test_generate_assistant_reply_passes_empty_history_correctly(monkeypatch) -> None:
    """
    With no prior messages, the request should still include the system message only.
    """
    captured = {}

    class FakeCompletions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="hello"))]
            )

    class FakeChat:
        def __init__(self):
            self.completions = FakeCompletions()

    class FakeClient:
        def __init__(self, api_key=None):
            self.chat = FakeChat()

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.llm.openai.AsyncOpenAI",
        FakeClient,
    )
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    reply = await generate_assistant_reply(
        instructions="Only system instructions",
        messages=[],
    )

    assert reply == "hello"
    assert captured["messages"] == [
        {"role": "system", "content": "Only system instructions"}
    ]