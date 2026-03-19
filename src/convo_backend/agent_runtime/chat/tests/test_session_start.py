"""
Tests for ChatInterviewSession.start().

These tests focus on deterministic interview startup:
- initialize when needed
- choose the first question from backend state
- mark question as asked
- return a frontend-safe response
- handle no-question completion path

Important
---------
These tests are intentionally provider-agnostic.
They validate session behavior, not any specific LLM vendor implementation.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.models import ChatMessage
from convo_backend.agent_runtime.chat.session import ChatInterviewSession


class DummyAsyncLock:
    """Simple async context manager used to stand in for InterviewContext._lock."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


@pytest.mark.asyncio
async def test_start_initializes_session_when_status_created(monkeypatch) -> None:
    """
    start() should call initialize() automatically when the session is still in 'created' state.
    """
    session = ChatInterviewSession(
        session_id="chat_start_init_001",
        participant_id="participant_001",
        participant_language="en",
    )

    initialize_mock = AsyncMock()
    monkeypatch.setattr(session, "initialize", initialize_mock)

    session.status = "created"
    session.study = {"endMessage": "Done."}
    session.questions = [
        {"question": "Tell me about the last time you used a travel booking product."}
    ]
    session.interview_context = SimpleNamespace(
        get_next_question_index=lambda: 1,
        questions_asked=set(),
        current_question_index=None,
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
    )

    monkeypatch.setattr(
        session,
        "_generate_opening_message",
        AsyncMock(return_value="Tell me about the last time you used a travel booking product."),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    response = await session.start()

    initialize_mock.assert_awaited_once()
    assert response.assistant_message.content == (
        "Tell me about the last time you used a travel booking product."
    )
    assert response.state.current_question_index == 1


@pytest.mark.asyncio
async def test_start_returns_first_question_and_updates_state(monkeypatch) -> None:
    """
    start() should:
    - pick the first question deterministically
    - mark it as asked
    - set current_question
    - return a main_question assistant message
    """
    session = ChatInterviewSession(
        session_id="chat_start_state_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session.status = "active"
    session.study = {
        "id": "study_001",
        "endMessage": "Thank you for your time, this concludes the interview",
    }
    session.questions = [
        {"question": "Tell me about the last time you used a travel booking product."},
        {"question": "What was frustrating about it?"},
    ]
    session.interview_context = SimpleNamespace(
        get_next_question_index=lambda: 1,
        questions_asked=set(),
        current_question_index=None,
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
    )

    monkeypatch.setattr(
        session,
        "_generate_opening_message",
        AsyncMock(return_value="Tell me about the last time you used a travel booking product."),
    )
    persist_mock = AsyncMock()
    monkeypatch.setattr(session, "_persist_transcript_snapshot", persist_mock)

    response = await session.start()

    assert response.interview_completed is False
    assert response.typing_hint_ms == 900

    assert response.assistant_message.role == "assistant"
    assert response.assistant_message.content == (
        "Tell me about the last time you used a travel booking product."
    )
    assert response.assistant_message.meta["type"] == "main_question"
    assert response.assistant_message.meta["question_index"] == 1

    assert session.current_question == 1
    assert session.questions_asked == {1}
    assert session.interview_context.questions_asked == {1}
    assert session.interview_context.current_question_index == 1

    assert len(session.messages) == 1
    assert isinstance(session.messages[0], ChatMessage)

    persist_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_start_returns_closing_message_when_no_questions(monkeypatch) -> None:
    """
    If no question is available, start() should immediately complete the interview
    and return the configured closing message.
    """
    session = ChatInterviewSession(
        session_id="chat_start_empty_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session.status = "active"
    session.study = {
        "id": "study_001",
        "endMessage": "Thank you for your time, this concludes the interview",
    }
    session.questions = []
    session.interview_context = SimpleNamespace(
        get_next_question_index=lambda: None,
        questions_asked=set(),
        current_question_index=None,
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
    )

    persist_mock = AsyncMock()
    monkeypatch.setattr(session, "_persist_transcript_snapshot", persist_mock)

    response = await session.start()

    assert response.interview_completed is True
    assert response.assistant_message.meta["type"] == "closing"
    assert response.assistant_message.content == (
        "Thank you for your time, this concludes the interview"
    )

    assert session.status == "completed"
    assert len(session.messages) == 1
    persist_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_start_raises_if_interview_context_missing() -> None:
    """
    start() should fail clearly if initialize() did not provide an interview context.
    """
    session = ChatInterviewSession(
        session_id="chat_start_missing_ctx",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.interview_context = None

    with pytest.raises(RuntimeError, match="was not initialized"):
        await session.start()


@pytest.mark.asyncio
async def test_start_uses_get_question_text_for_first_question(monkeypatch) -> None:
    """
    start() should resolve the first question text through _get_question_text()
    rather than hardcoding question access.
    """
    session = ChatInterviewSession(
        session_id="chat_start_get_text_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [{"question": "Placeholder"}]
    session.interview_context = SimpleNamespace(
        get_next_question_index=lambda: 1,
        questions_asked=set(),
        current_question_index=None,
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
    )

    monkeypatch.setattr(
        session,
        "_get_question_text",
        lambda idx: "Resolved first question text",
    )
    monkeypatch.setattr(
        session,
        "_generate_opening_message",
        AsyncMock(return_value="Resolved first question text"),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    response = await session.start()

    assert response.assistant_message.content == "Resolved first question text"


@pytest.mark.asyncio
async def test_start_serialized_state_matches_runtime(monkeypatch) -> None:
    """
    The state returned from start() should reflect the runtime state after the
    first question is marked as asked.
    """
    session = ChatInterviewSession(
        session_id="chat_start_serialized_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [
        {"question": "Question one"},
        {"question": "Question two"},
        {"question": "Question three"},
    ]
    session.interview_context = SimpleNamespace(
        get_next_question_index=lambda: 1,
        questions_asked=set(),
        current_question_index=None,
        dynamic_questions=[],
        questions_skipped_by_branch=set(),
        _lock=DummyAsyncLock(),
    )

    monkeypatch.setattr(
        session,
        "_generate_opening_message",
        AsyncMock(return_value="Question one"),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    response = await session.start()

    assert response.state.session_id == "chat_start_serialized_001"
    assert response.state.participant_id == "participant_001"
    assert response.state.status == "active"
    assert response.state.current_question_index == 1
    assert response.state.total_questions == 3
    assert response.state.questions_asked == [1]
    assert response.state.questions_completed == []
    assert response.state.questions_skipped == []
    assert response.state.dynamic_question_count == 0