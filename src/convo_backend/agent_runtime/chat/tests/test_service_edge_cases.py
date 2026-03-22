"""
Edge-case tests for ChatInterviewService.

These tests focus on failure and cleanup behavior beyond the happy path:
- start failure
- close failure propagation
- registry consistency after failures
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
async def test_start_session_does_not_store_session_if_start_fails(monkeypatch) -> None:
    """
    If session.start() fails, the session should not remain in the registry.
    """
    created_sessions = []

    class FakeSession:
        def __init__(self, session_id: str, participant_id: str, participant_language=None):
            self.session_id = session_id
            self.participant_id = participant_id
            self.participant_language = participant_language
            self.initialize = AsyncMock(side_effect=RuntimeError("initialize failed"))
            self.start = AsyncMock(side_effect=RuntimeError("start failed"))
            self.close = AsyncMock()
            self.messages = []
            created_sessions.append(self)

        def _serialize_state(self):
            raise AssertionError("Should not be called")

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.service.ChatInterviewSession",
        FakeSession,
    )

    service = ChatInterviewService()

    with pytest.raises(RuntimeError, match="start failed"):
        await service.start_session(participant_id="participant_001", language="en")

    assert len(created_sessions) == 1
    assert created_sessions[0].start.await_count == 1
    assert service._sessions == {}


@pytest.mark.asyncio
async def test_close_session_propagates_close_error_and_removes_session(monkeypatch) -> None:
    """
    If session.close() raises, the error should propagate, but the service should
    still remove the session from the registry to avoid leaks.
    """
    class FakeSession:
        def __init__(self):
            self.close = AsyncMock(side_effect=RuntimeError("close failed"))
            self.messages = []

        def _serialize_state(self):
            raise AssertionError("Should not be called")

    service = ChatInterviewService()
    service._sessions["chat_edge_close_001"] = FakeSession()

    with pytest.raises(RuntimeError, match="close failed"):
        await service.close_session("chat_edge_close_001")

    assert "chat_edge_close_001" not in service._sessions


@pytest.mark.asyncio
async def test_get_session_messages_returns_message_history_contents() -> None:
    """
    Service should return the stored message history content.
    """
    messages = [
        ChatMessage(
            role="assistant",
            content="Question one",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        )
    ]

    class FakeSession:
        def __init__(self):
            self.messages = messages
            self.close = AsyncMock()

        def _serialize_state(self):
            raise AssertionError("Should not be called")

    service = ChatInterviewService()
    service._sessions["chat_edge_messages_001"] = FakeSession()

    result = await service.get_session_messages("chat_edge_messages_001")

    assert result == messages
    assert result[0].content == "Question one"


@pytest.mark.asyncio
async def test_get_session_state_returns_live_state_object_reference() -> None:
    """
    Current service behavior returns the state object produced by the session
    without copying it. This test documents that behavior.
    """
    state = ChatSessionState(
        session_id="chat_edge_state_001",
        participant_id="participant_001",
        status="active",
        current_question_index=1,
        total_questions=3,
        questions_asked=[1],
        questions_completed=[],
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
    service._sessions["chat_edge_state_001"] = FakeSession()

    result = await service.get_session_state("chat_edge_state_001")

    assert result is state
    assert result.session_id == "chat_edge_state_001"


@pytest.mark.asyncio
async def test_submit_message_propagates_runtime_error_from_session() -> None:
    """
    Service should not swallow submit_user_message() errors; route layer is
    responsible for mapping them to HTTP responses.
    """
    class FakeSession:
        def __init__(self):
            self.submit_user_message = AsyncMock(
                side_effect=RuntimeError("session already completed")
            )
            self.close = AsyncMock()
            self.messages = []

        def _serialize_state(self):
            raise AssertionError("Should not be called")

    service = ChatInterviewService()
    service._sessions["chat_edge_submit_001"] = FakeSession()

    with pytest.raises(RuntimeError, match="session already completed"):
        await service.submit_message("chat_edge_submit_001", "Hello")


@pytest.mark.asyncio
async def test_start_session_accepts_none_language(monkeypatch) -> None:
    """
    start_session() should allow language=None and pass it through to the session.
    """
    expected_response = ChatTurnResponse(
        assistant_message=ChatMessage(
            role="assistant",
            content="Hello",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        ),
        state=ChatSessionState(
            session_id="placeholder",
            participant_id="participant_001",
            status="active",
            current_question_index=1,
            total_questions=1,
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
            self.close = AsyncMock()
            self.messages = []
            created_sessions.append(self)

        def _serialize_state(self):
            return expected_response.state

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.service.ChatInterviewSession",
        FakeSession,
    )

    service = ChatInterviewService()
    result = await service.start_session(participant_id="participant_001", language=None)

    assert result == expected_response
    assert len(created_sessions) == 1
    assert created_sessions[0].participant_language is None


@pytest.mark.asyncio
async def test_start_session_replaces_existing_session_even_if_close_warns(monkeypatch) -> None:
    """
    If an existing session close fails during replacement, the new session should
    still become the active one for the participant.
    """
    created_sessions = []

    class FakeSession:
        def __init__(self, session_id: str, participant_id: str, participant_language=None):
            self.session_id = session_id
            self.participant_id = participant_id
            self.participant_language = participant_language
            self.initialize = AsyncMock()
            self.start = AsyncMock(
                return_value=ChatTurnResponse(
                    assistant_message=ChatMessage(
                        role="assistant",
                        content="Hello",
                        timestamp=1710000000.0,
                        meta={"type": "main_question", "question_index": 1},
                    ),
                    state=ChatSessionState(
                        session_id=session_id,
                        participant_id=participant_id,
                        status="active",
                        current_question_index=1,
                        total_questions=1,
                        questions_asked=[1],
                        questions_completed=[],
                        questions_skipped=[],
                        dynamic_question_count=0,
                    ),
                    interview_completed=False,
                    typing_hint_ms=900,
                )
            )
            self.close = AsyncMock()
            self.messages = []
            created_sessions.append(self)

        def _serialize_state(self):
            raise AssertionError("Should not be called")

    session_ids = iter(["chat_replace_first", "chat_replace_second"])

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.service.ChatInterviewSession",
        FakeSession,
    )

    service = ChatInterviewService()
    monkeypatch.setattr(service, "_generate_session_id", lambda: next(session_ids))

    await service.start_session(participant_id="participant_001", language="en")
    created_sessions[0].close.side_effect = RuntimeError("close failed")

    await service.start_session(participant_id="participant_001", language="en")

    assert service._participant_sessions["participant_001"] == "chat_replace_second"
    assert "chat_replace_second" in service._sessions
