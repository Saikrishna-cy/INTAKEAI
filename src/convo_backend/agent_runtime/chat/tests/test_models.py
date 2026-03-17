"""
Tests for transport-level chat models.

These tests verify that the frontend-facing payload objects:
- construct correctly
- preserve defaults
- serialize to the expected dict shape
"""

from __future__ import annotations

from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)


def test_chat_message_creation_defaults() -> None:
    """
    ChatMessage should support minimal construction and default meta/timestamp behavior.
    """
    message = ChatMessage(
        role="assistant",
        content="Hello there.",
    )

    assert message.role == "assistant"
    assert message.content == "Hello there."
    assert isinstance(message.timestamp, float)
    assert isinstance(message.meta, dict)
    assert message.meta == {}


def test_chat_message_to_dict(sample_chat_message: ChatMessage) -> None:
    """
    ChatMessage.to_dict() should return the exact frontend-safe shape.
    """
    payload = sample_chat_message.to_dict()

    assert payload == {
        "role": "assistant",
        "content": "Tell me about the last time you used a travel booking product.",
        "timestamp": 1710000000.0,
        "meta": {
            "type": "main_question",
            "question_index": 1,
        },
    }


def test_chat_session_state_creation(sample_chat_state: ChatSessionState) -> None:
    """
    ChatSessionState should preserve explicit values used by the API layer.
    """
    assert sample_chat_state.session_id == "chat_test_001"
    assert sample_chat_state.participant_id == "participant_test_001"
    assert sample_chat_state.status == "active"
    assert sample_chat_state.current_question_index == 2
    assert sample_chat_state.total_questions == 5
    assert sample_chat_state.questions_asked == [1, 2]
    assert sample_chat_state.questions_completed == [1]
    assert sample_chat_state.questions_skipped == [4]
    assert sample_chat_state.dynamic_question_count == 1


def test_chat_session_state_to_dict(sample_chat_state: ChatSessionState) -> None:
    """
    ChatSessionState.to_dict() should return the exact shape expected by the frontend.
    """
    payload = sample_chat_state.to_dict()

    assert payload == {
        "session_id": "chat_test_001",
        "participant_id": "participant_test_001",
        "status": "active",
        "current_question_index": 2,
        "total_questions": 5,
        "questions_asked": [1, 2],
        "questions_completed": [1],
        "questions_skipped": [4],
        "dynamic_question_count": 1,
    }


def test_chat_turn_response_creation(
    sample_turn_response: ChatTurnResponse,
    sample_chat_message: ChatMessage,
    sample_chat_state: ChatSessionState,
) -> None:
    """
    ChatTurnResponse should preserve assistant message, state, and completion flags.
    """
    assert sample_turn_response.assistant_message == sample_chat_message
    assert sample_turn_response.state == sample_chat_state
    assert sample_turn_response.interview_completed is False
    assert sample_turn_response.typing_hint_ms == 900


def test_chat_turn_response_to_dict(sample_turn_response: ChatTurnResponse) -> None:
    """
    ChatTurnResponse.to_dict() should produce a stable JSON-safe transport payload.
    """
    payload = sample_turn_response.to_dict()

    assert payload == {
        "assistant_message": {
            "role": "assistant",
            "content": "Tell me about the last time you used a travel booking product.",
            "timestamp": 1710000000.0,
            "meta": {
                "type": "main_question",
                "question_index": 1,
            },
        },
        "state": {
            "session_id": "chat_test_001",
            "participant_id": "participant_test_001",
            "status": "active",
            "current_question_index": 2,
            "total_questions": 5,
            "questions_asked": [1, 2],
            "questions_completed": [1],
            "questions_skipped": [4],
            "dynamic_question_count": 1,
        },
        "interview_completed": False,
        "typing_hint_ms": 900,
    }


def test_chat_turn_response_completed_flag() -> None:
    """
    Completed interviews should serialize the completion flag correctly.
    """
    message = ChatMessage(
        role="assistant",
        content="Hiermee sluiten we ons interview af. Bedankt voor uw tijd.",
        timestamp=1710000002.0,
        meta={"type": "closing"},
    )
    state = ChatSessionState(
        session_id="chat_test_completed",
        participant_id="participant_test_002",
        status="completed",
        current_question_index=None,
        total_questions=3,
        questions_asked=[1, 2, 3],
        questions_completed=[1, 2, 3],
        questions_skipped=[],
        dynamic_question_count=0,
    )
    response = ChatTurnResponse(
        assistant_message=message,
        state=state,
        interview_completed=True,
        typing_hint_ms=900,
    )

    payload = response.to_dict()

    assert payload["interview_completed"] is True
    assert payload["state"]["status"] == "completed"
    assert payload["assistant_message"]["meta"]["type"] == "closing"
