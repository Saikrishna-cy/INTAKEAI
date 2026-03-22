"""
Tests for ChatInterviewService.

These tests verify that the service layer:
- creates sessions
- stores them in the registry
- delegates message handling
- exposes state and message history
- closes sessions cleanly
- raises appropriate errors for missing sessions
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)
from convo_backend.agent_runtime.chat.service import ChatInterviewService


@pytest.mark.asyncio
async def test_start_session_creates_and_stores_session(monkeypatch) -> None:
    """
    start_session() should:
    - create a ChatInterviewSession
    - start it
    - store it in the service registry
    - return the ChatTurnResponse from session.start()
    """
    expected_response = ChatTurnResponse(
        assistant_message=ChatMessage(
            role="assistant",
            content="Hello, let's begin.",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        state=ChatSessionState(
            session_id="placeholder",
            participant_id="participant_001",
            status="active",
            current_question_index=1,
            total_questions=3,
            questions_asked=[1],
            questions_completed=[],
            questions_skipped=[],
            dynamic_question_count=0,
        ),
        interview_completed=False,
        typing_hint_ms=900,
    )

    created_sessions = []

    class FakeSession:
        def __init__(self, session_id: str, participant_id: str, participant_language=None):
            self.session_id = session_id
            self.participant_id = participant_id
            self.participant_language = participant_language
            self.initialize = AsyncMock()
            self.start = AsyncMock(return_value=expected_response)
            self.submit_user_message = AsyncMock()
            self.close = AsyncMock()
            self.messages = []
            self._state = expected_response.state
            created_sessions.append(self)

        def _serialize_state(self):
            return self._state

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.service.ChatInterviewSession",
        FakeSession,
    )

    service = ChatInterviewService()
    result = await service.start_session(participant_id="participant_001", language="en")

    assert result == expected_response
    assert len(created_sessions) == 1

    created = created_sessions[0]
    created.start.assert_awaited_once()

    assert created.session_id in service._sessions
    assert service._sessions[created.session_id] is created


@pytest.mark.asyncio
async def test_submit_message_delegates_to_session(monkeypatch) -> None:
    """
    submit_message() should forward the text to the stored session object.
    """
    expected_response = ChatTurnResponse(
        assistant_message=ChatMessage(
            role="assistant",
            content="What happened next?",
            timestamp=1710000001.0,
            meta={"type": "follow_up", "question_index": 1},
        ),
        state=ChatSessionState(
            session_id="chat_test_submit",
            participant_id="participant_001",
            status="active",
            current_question_index=1,
            total_questions=3,
            questions_asked=[1],
            questions_completed=[],
            questions_skipped=[],
            dynamic_question_count=0,
        ),
        interview_completed=False,
        typing_hint_ms=900,
    )

    class FakeSession:
        def __init__(self):
            self.submit_user_message = AsyncMock(return_value=expected_response)
            self.close = AsyncMock()
            self.messages = []
            self._state = expected_response.state

        def _serialize_state(self):
            return self._state

    service = ChatInterviewService()
    service._sessions["chat_test_submit"] = FakeSession()

    result = await service.submit_message(
        session_id="chat_test_submit",
        text="I used it last week.",
    )

    assert result == expected_response
    service._sessions["chat_test_submit"].submit_user_message.assert_awaited_once_with(
        "I used it last week."
    )


@pytest.mark.asyncio
async def test_submit_message_raises_for_missing_session() -> None:
    """
    submit_message() should raise KeyError for unknown session IDs.
    """
    service = ChatInterviewService()

    with pytest.raises(KeyError):
        await service.submit_message("missing_session", "hello")


@pytest.mark.asyncio
async def test_get_session_state_returns_serialized_state() -> None:
    """
    get_session_state() should return the session's frontend-safe state object.
    """
    state = ChatSessionState(
        session_id="chat_state_test",
        participant_id="participant_002",
        status="active",
        current_question_index=2,
        total_questions=4,
        questions_asked=[1, 2],
        questions_completed=[1],
        questions_skipped=[],
        dynamic_question_count=0,
    )

    class FakeSession:
        def __init__(self):
            self.messages = []
            self.close = AsyncMock()

        def _serialize_state(self):
            return state

    service = ChatInterviewService()
    service._sessions["chat_state_test"] = FakeSession()

    result = await service.get_session_state("chat_state_test")

    assert result == state


@pytest.mark.asyncio
async def test_get_session_messages_returns_message_history() -> None:
    """
    get_session_messages() should expose the stored message history.
    """
    messages = [
        ChatMessage(
            role="assistant",
            content="Question one.",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        ChatMessage(
            role="participant",
            content="My answer.",
            timestamp=1710000001.0,
            meta={},
        ),
    ]

    class FakeSession:
        def __init__(self):
            self.messages = messages
            self.close = AsyncMock()

        def _serialize_state(self):
            raise AssertionError("Not needed in this test")

    service = ChatInterviewService()
    service._sessions["chat_messages_test"] = FakeSession()

    result = await service.get_session_messages("chat_messages_test")

    assert result == messages


@pytest.mark.asyncio
async def test_get_session_state_raises_for_missing_session() -> None:
    """
    get_session_state() should raise KeyError for unknown session IDs.
    """
    service = ChatInterviewService()

    with pytest.raises(KeyError):
        await service.get_session_state("missing_state_session")


@pytest.mark.asyncio
async def test_get_session_messages_raises_for_missing_session() -> None:
    """
    get_session_messages() should raise KeyError for unknown session IDs.
    """
    service = ChatInterviewService()

    with pytest.raises(KeyError):
        await service.get_session_messages("missing_messages_session")


@pytest.mark.asyncio
async def test_close_session_closes_and_removes_session() -> None:
    """
    close_session() should:
    - await session.close()
    - remove the session from the registry
    """
    class FakeSession:
        def __init__(self):
            self.close = AsyncMock()
            self.messages = []

        def _serialize_state(self):
            raise AssertionError("Not needed in this test")

    service = ChatInterviewService()
    service._sessions["chat_close_test"] = FakeSession()

    await service.close_session("chat_close_test")

    assert "chat_close_test" not in service._sessions


@pytest.mark.asyncio
async def test_close_session_raises_for_missing_session() -> None:
    """
    close_session() should raise KeyError for unknown session IDs.
    """
    service = ChatInterviewService()

    with pytest.raises(KeyError):
        await service.close_session("missing_close_session")


@pytest.mark.asyncio
async def test_start_session_rejects_empty_participant_id() -> None:
    """
    start_session() should reject empty participant IDs at the service boundary.
    """
    service = ChatInterviewService()

    with pytest.raises(ValueError):
        await service.start_session(participant_id="", language="en")


@pytest.mark.asyncio
async def test_start_session_replaces_existing_session_for_same_participant(monkeypatch) -> None:
    """
    start_session() should close and replace the previous active session for the
    same participant so only one active session remains.
    """
    created_sessions = []

    class FakeSession:
        def __init__(self, session_id: str, participant_id: str, participant_language=None):
            self.session_id = session_id
            self.participant_id = participant_id
            self.participant_language = participant_language
            self.initialize = AsyncMock()
            self.start = AsyncMock()
            self.close = AsyncMock()
            self.messages = []
            self._state = ChatSessionState(
                session_id=session_id,
                participant_id=participant_id,
                status="active",
                current_question_index=1,
                total_questions=1,
                questions_asked=[1],
                questions_completed=[],
                questions_skipped=[],
                dynamic_question_count=0,
            )
            self.start.return_value = ChatTurnResponse(
                assistant_message=ChatMessage(
                    role="assistant",
                    content=f"Session {session_id}",
                    timestamp=1710000000.0,
                    meta={"type": "main_question", "question_index": 1},
                ),
                state=self._state,
                interview_completed=False,
                typing_hint_ms=900,
            )
            created_sessions.append(self)

        def _serialize_state(self):
            return self._state

    session_ids = iter(["chat_first", "chat_second"])

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.service.ChatInterviewSession",
        FakeSession,
    )

    service = ChatInterviewService()
    monkeypatch.setattr(service, "_generate_session_id", lambda: next(session_ids))

    first_result = await service.start_session(participant_id="participant_001", language="en")
    second_result = await service.start_session(participant_id="participant_001", language="en")

    assert first_result.state.session_id == "chat_first"
    assert second_result.state.session_id == "chat_second"
    assert created_sessions[0].close.await_count == 1
    assert "chat_first" not in service._sessions
    assert service._participant_sessions["participant_001"] == "chat_second"
    assert service._sessions["chat_second"] is created_sessions[1]
