"""
Tests for ChatInterviewSession.submit_user_message().

These tests focus on the main turn loop:
- storing participant messages
- running engines
- Smart Skip handling
- follow-up vs next-question branching
- question completion
- end-of-interview completion

Important
---------
These tests are intentionally provider-agnostic.
They validate session orchestration and state transitions, not direct SDK calls.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.session import ChatInterviewSession


class DummyAsyncLock:
    """Simple async context manager to stand in for InterviewContext._lock."""

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class DummyMemoryEngine:
    """Minimal memory engine stub with configurable completeness."""

    def __init__(self, completeness_score: float):
        self.completeness_score = completeness_score
        self.finalize_question_summary = AsyncMock()

    def get_completeness_score(self, question_index: int, context) -> float:
        return self.completeness_score


class DummyOrchestrator:
    """Minimal orchestrator stub for submit_user_message tests."""

    def __init__(self, memory_engine: DummyMemoryEngine | None = None):
        self._memory_engine = memory_engine
        self.on_user_speech = AsyncMock()
        self.get_questions_to_skip = AsyncMock(return_value=set())

    def get_engine(self, name: str):
        if name == "memory":
            return self._memory_engine
        return None


@pytest.mark.asyncio
async def test_submit_user_message_rejects_empty_text() -> None:
    """
    submit_user_message() should reject empty participant messages.
    """
    session = ChatInterviewSession(
        session_id="chat_submit_empty",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.interview_context = object()
    session.orchestrator = object()

    with pytest.raises(ValueError, match="cannot be empty"):
        await session.submit_user_message("   ")


@pytest.mark.asyncio
async def test_submit_user_message_raises_if_session_not_initialized() -> None:
    """
    submit_user_message() should fail clearly if core runtime objects are missing.
    """
    session = ChatInterviewSession(
        session_id="chat_submit_uninit",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.interview_context = None
    session.orchestrator = None

    with pytest.raises(RuntimeError, match="not initialized"):
        await session.submit_user_message("Hello")


@pytest.mark.asyncio
async def test_submit_user_message_rejects_after_completion() -> None:
    """
    submit_user_message() should reject new input once the session is completed.
    """
    session = ChatInterviewSession(
        session_id="chat_submit_completed",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "completed"
    session.interview_context = object()
    session.orchestrator = object()

    with pytest.raises(RuntimeError, match="Cannot submit message"):
        await session.submit_user_message("Hello")


@pytest.mark.asyncio
async def test_submit_user_message_transitions_to_next_question(monkeypatch) -> None:
    """
    A sufficiently complete answer should:
    - store participant message
    - run engines
    - finalize current question
    - move to the next deterministic question
    - append assistant reply
    """
    memory_engine = DummyMemoryEngine(completeness_score=0.80)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_next_q",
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
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: 2,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value=set()),
    )
    monkeypatch.setattr(
        session,
        "_finalize_current_question",
        AsyncMock(),
    )
    monkeypatch.setattr(
        session,
        "_generate_next_question_message",
        AsyncMock(return_value="Question two"),
    )
    monkeypatch.setattr(
        session,
        "_persist_transcript_snapshot",
        AsyncMock(),
    )

    response = await session.submit_user_message("Here is a detailed enough answer.")

    orchestrator.on_user_speech.assert_awaited_once_with("Here is a detailed enough answer.")
    session._finalize_current_question.assert_awaited_once_with(1)  # type: ignore[attr-defined]
    session._generate_next_question_message.assert_awaited_once_with(  # type: ignore[attr-defined]
        next_question_index=2,
        next_question_text="Question two",
    )

    assert response.interview_completed is False
    assert response.assistant_message.content == "Question two"
    assert response.assistant_message.meta["type"] == "main_question"
    assert response.assistant_message.meta["question_index"] == 2

    assert session.current_question == 2
    assert session.questions_asked == {1, 2}
    assert session.interview_context.questions_asked == {1, 2}
    assert session.interview_context.current_question_index == 2
    assert len(session.messages) == 2  # participant + assistant


@pytest.mark.asyncio
async def test_submit_user_message_asks_followup_for_shallow_answer(monkeypatch) -> None:
    """
    A shallow answer with no prior follow-up should:
    - stay on the current question
    - increment follow-up count
    - generate one follow-up
    """
    monkeypatch.delenv("CHAT_DISABLE_FOLLOWUPS", raising=False)

    memory_engine = DummyMemoryEngine(completeness_score=0.10)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_followup",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [{"question": "Question one"}]
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: 1,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value=set()),
    )
    finalize_mock = AsyncMock()
    monkeypatch.setattr(session, "_finalize_current_question", finalize_mock)
    monkeypatch.setattr(
        session,
        "_generate_followup_message",
        AsyncMock(return_value="Could you tell me a bit more about that?"),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    response = await session.submit_user_message("Not sure.")

    finalize_mock.assert_not_awaited()
    session._generate_followup_message.assert_awaited_once_with(  # type: ignore[attr-defined]
        current_question_index=1,
        current_question_text="Question one",
    )

    assert session.current_question == 1
    assert session.followup_counts[1] == 1
    assert response.assistant_message.meta["type"] == "follow_up"
    assert response.assistant_message.meta["question_index"] == 1
    assert response.assistant_message.content == "Could you tell me a bit more about that?"


@pytest.mark.asyncio
async def test_submit_user_message_skips_followup_when_disabled_by_env(monkeypatch) -> None:
    """
    With CHAT_DISABLE_FOLLOWUPS=true, a shallow answer should:
    - finalize the current question
    - move to the next primary question
    - format the next question deterministically
    - never call the LLM for that transition
    """
    monkeypatch.setenv("CHAT_DISABLE_FOLLOWUPS", "true")

    memory_engine = DummyMemoryEngine(completeness_score=0.10)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_followup_disabled",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [
        {"question": "Question one"},
        {"question": "Question two"},
    ]
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: 2,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value=set()),
    )
    llm_reply_mock = AsyncMock(return_value="This should not be used.")
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.generate_assistant_reply",
        llm_reply_mock,
    )
    finalize_mock = AsyncMock()
    followup_mock = AsyncMock(return_value="Could you tell me a bit more about that?")
    monkeypatch.setattr(session, "_finalize_current_question", finalize_mock)
    monkeypatch.setattr(session, "_generate_followup_message", followup_mock)
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    response = await session.submit_user_message("Not sure.")

    finalize_mock.assert_awaited_once_with(1)
    followup_mock.assert_not_awaited()
    llm_reply_mock.assert_not_awaited()

    assert session.current_question == 2
    assert session.questions_asked == {1, 2}
    assert session.interview_context.questions_asked == {1, 2}
    assert session.interview_context.current_question_index == 2
    assert session.followup_counts == {}
    assert response.assistant_message.meta["type"] == "main_question"
    assert response.assistant_message.meta["question_index"] == 2
    assert (
        response.assistant_message.content
        == "Thank you. Moving to the next question. Question two"
    )


@pytest.mark.asyncio
async def test_submit_user_message_completes_interview_when_no_next_question(monkeypatch) -> None:
    """
    If the current question is finalized and no next question remains,
    submit_user_message() should return the closing message and mark the
    session completed.
    """
    memory_engine = DummyMemoryEngine(completeness_score=0.75)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_complete",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.study = {
        "id": "study_001",
        "endMessage": "Thank you for your time, this concludes the interview",
    }
    session.questions = [{"question": "Final question"}]
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: None,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value=set()),
    )
    monkeypatch.setattr(session, "_finalize_current_question", AsyncMock())
    persist_mock = AsyncMock()
    monkeypatch.setattr(session, "_persist_transcript_snapshot", persist_mock)

    response = await session.submit_user_message("A complete answer.")

    assert response.interview_completed is True
    assert response.assistant_message.meta["type"] == "closing"
    assert response.assistant_message.content == (
        "Thank you for your time, this concludes the interview"
    )
    assert session.status == "completed"
    assert session.current_question is None
    persist_mock.assert_awaited_once()


@pytest.mark.asyncio
async def test_submit_user_message_updates_smart_skip_state(monkeypatch) -> None:
    """
    Newly detected pre-answered questions should be added to:
    - local questions_answered_by_user
    - interview_context.questions_skipped_by_user
    - skip instruction block
    """
    memory_engine = DummyMemoryEngine(completeness_score=0.80)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_skip",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [
        {"question": "Question one"},
        {"question": "Question two"},
        {"question": "Question three"},
        {"question": "Question four"},
    ]
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: 2,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value={3}),
    )
    monkeypatch.setattr(session, "_finalize_current_question", AsyncMock())
    monkeypatch.setattr(
        session,
        "_generate_next_question_message",
        AsyncMock(return_value="Question two"),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    await session.submit_user_message("I also already answered question three.")

    assert session.questions_answered_by_user == {3}
    assert session.interview_context.questions_skipped_by_user == {3}
    assert "Smart Skip" in session._skip_ctx_string
    assert 'Q3: "Question three"' in session._skip_ctx_string


@pytest.mark.asyncio
async def test_submit_user_message_never_smart_skips_current_question(monkeypatch) -> None:
    """
    Even if Smart Skip returns the current active question index, it must be discarded.
    """
    memory_engine = DummyMemoryEngine(completeness_score=0.80)
    orchestrator = DummyOrchestrator(memory_engine=memory_engine)
    orchestrator.get_questions_to_skip = lambda: set()

    session = ChatInterviewSession(
        session_id="chat_submit_no_skip_current",
        participant_id="participant_001",
        participant_language="en",
    )
    session.status = "active"
    session.study = {"id": "study_001", "endMessage": "Done."}
    session.questions = [{"question": "Question one"}, {"question": "Question two"}]
    session.current_question = 1
    session.questions_asked = {1}
    session.orchestrator = orchestrator
    session.matcher = object()

    session.interview_context = SimpleNamespace(
        current_question_index=1,
        questions_asked={1},
        questions_completed=set(),
        questions_skipped_by_user=set(),
        questions_skipped_by_branch=set(),
        dynamic_questions=[],
        _lock=DummyAsyncLock(),
        get_next_question_index=lambda: 2,
    )

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.detect_preanswered_questions",
        AsyncMock(return_value={1}),
    )
    monkeypatch.setattr(session, "_finalize_current_question", AsyncMock())
    monkeypatch.setattr(
        session,
        "_generate_next_question_message",
        AsyncMock(return_value="Question two"),
    )
    monkeypatch.setattr(session, "_persist_transcript_snapshot", AsyncMock())

    await session.submit_user_message("Answer to current question.")

    assert session.questions_answered_by_user == set()
    assert session.interview_context.questions_skipped_by_user == set()
    assert session._skip_ctx_string == ""