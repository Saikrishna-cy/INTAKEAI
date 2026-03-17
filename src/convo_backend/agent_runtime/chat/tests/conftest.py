"""
Shared pytest fixtures for chat interviewer tests.

These fixtures are designed to support:
- model tests
- service tests
- session tests
- route tests

They intentionally provide lightweight mock/stub objects so individual test
files can stay focused on one layer at a time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

import pytest

from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)


@pytest.fixture
def sample_chat_message() -> ChatMessage:
    """A representative assistant chat message."""
    return ChatMessage(
        role="assistant",
        content="Tell me about the last time you used a travel booking product.",
        timestamp=1710000000.0,
        meta={"type": "main_question", "question_index": 1},
    )


@pytest.fixture
def sample_participant_message() -> ChatMessage:
    """A representative participant chat message."""
    return ChatMessage(
        role="participant",
        content="I used it last week when booking a flight.",
        timestamp=1710000001.0,
        meta={"source": "text_input"},
    )


@pytest.fixture
def sample_chat_state() -> ChatSessionState:
    """A representative frontend-facing session state."""
    return ChatSessionState(
        session_id="chat_test_001",
        participant_id="participant_test_001",
        status="active",
        current_question_index=2,
        total_questions=5,
        questions_asked=[1, 2],
        questions_completed=[1],
        questions_skipped=[4],
        dynamic_question_count=1,
    )


@pytest.fixture
def sample_turn_response(
    sample_chat_message: ChatMessage,
    sample_chat_state: ChatSessionState,
) -> ChatTurnResponse:
    """A representative chat turn response returned to the frontend."""
    return ChatTurnResponse(
        assistant_message=sample_chat_message,
        state=sample_chat_state,
        interview_completed=False,
        typing_hint_ms=900,
    )


@pytest.fixture
def sample_message_history(
    sample_chat_message: ChatMessage,
    sample_participant_message: ChatMessage,
) -> List[ChatMessage]:
    """Small mixed chat history for LLM/session tests."""
    return [
        sample_chat_message,
        sample_participant_message,
    ]


@pytest.fixture
def mock_study_bundle() -> Dict[str, Any]:
    """
    Mock study/questions/agent bundle aligned with session mock mode.
    Useful later in session tests.
    """
    return {
        "study": {
            "id": "mock-study-001",
            "title": "Mock Chat Interview Study",
            "goal": "Smoke test the text-based interview runtime end-to-end.",
            "context": "This is mock data used for local backend validation.",
            "language": "en",
            "endMessage": "Hiermee sluiten we ons interview af. Bedankt voor uw tijd.",
        },
        "questions": [
            {
                "id": "mock-q1",
                "question": "Tell me about the last time you used a travel booking product.",
                "presentation_mode": "IN_DEPTH_ANSWER",
                "question_type": "OPEN_ENDED",
                "question_type_configuration": {},
                "order": 1,
                "translated_question": None,
                "has_cached_translation": False,
                "needs_runtime_translation": False,
                "target_language": "en",
                "branching_rules": [],
            },
            {
                "id": "mock-q2",
                "question": "What was the most frustrating part of that experience?",
                "presentation_mode": "IN_DEPTH_ANSWER",
                "question_type": "OPEN_ENDED",
                "question_type_configuration": {},
                "order": 2,
                "translated_question": None,
                "has_cached_translation": False,
                "needs_runtime_translation": False,
                "target_language": "en",
                "branching_rules": [],
            },
        ],
        "agent": {
            "tone": "professional and conversational",
            "confidence": "high",
            "instructions": "Be concise, curious, and neutral.",
        },
        "participant_language": "en",
    }


@dataclass
class DummyMatcher:
    """
    Minimal matcher stub for future tests.
    """
    detected_questions: set[int] | None = None
    registered_dynamic_questions: List[tuple[str, int]] | None = None

    def __post_init__(self) -> None:
        if self.detected_questions is None:
            self.detected_questions = set()
        if self.registered_dynamic_questions is None:
            self.registered_dynamic_questions = []

    async def detect_answered_questions(
        self,
        user_speech: str,
        exclude_indices: set[int],
        threshold: float = 0.55,
    ) -> set[int]:
        return set(q for q in self.detected_questions if q not in exclude_indices)

    async def add_dynamic_question(self, question_text: str, question_index: int) -> None:
        self.registered_dynamic_questions.append((question_text, question_index))

    async def close(self) -> None:
        return None
