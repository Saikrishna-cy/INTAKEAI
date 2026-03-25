"""
Tests for ChatInterviewSession.initialize().

These tests verify:
- mock-mode initialization
- production guard for mock mode
- prompt construction
- orchestrator setup
- matcher setup
- failure path when study/agent cannot be loaded

Important
---------
These tests are intentionally provider-agnostic. They do not assume:
- direct OpenAI client construction
- hardcoded vendor-specific behavior
- model selection details

The session layer should only depend on:
- orchestrator setup
- matcher initialization
- study/question loading
- prompt/context construction
"""

from __future__ import annotations

from unittest.mock import AsyncMock, Mock

import pytest

from convo_backend.agent_runtime.chat.session import ChatInterviewSession


class DummyMatcher:
    """Simple matcher placeholder returned by initialize_chat_matcher."""
    pass


class FakeMemoryEngine:
    """
    Minimal fake memory engine that records callback wiring.

    The real engine exposes a synchronous setter, so this test double
    should use a normal Mock rather than AsyncMock.
    """

    def __init__(self):
        self.set_context_update_callback = Mock()


class FakeBranchingEngine:
    """
    Minimal fake branching engine that records callback wiring.

    The real engine exposes a synchronous setter, so this test double
    should use a normal Mock rather than AsyncMock.
    """

    def __init__(self):
        self.set_prompt_update_callback = Mock()


class FakeOrchestrator:
    """
    Minimal orchestrator double for initialize() tests.

    Keeps track of:
    - registered engines
    - initialize() calls
    - branching engine callback wiring
    """

    def __init__(self):
        self.registered_engines = []
        self.initialize = AsyncMock()
        self._branching_engine = FakeBranchingEngine()

    def register_engine(self, engine):
        self.registered_engines.append(engine)

    def get_engine(self, name: str):
        if name == "branching":
            return self._branching_engine
        return None


@pytest.mark.asyncio
async def test_initialize_uses_mock_bundle_when_mock_mode_enabled(monkeypatch) -> None:
    """
    With CHAT_INTERVIEW_USE_MOCK_DATA=true, initialize() should use the local
    mock study bundle instead of Supabase.
    """
    monkeypatch.setenv("CHAT_INTERVIEW_USE_MOCK_DATA", "true")
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    fake_orchestrator = FakeOrchestrator()
    memory_engine = FakeMemoryEngine()

    def fake_memory_engine_factory():
        return memory_engine

    matcher_mock = AsyncMock(return_value=DummyMatcher())
    fetch_mock = AsyncMock()
    set_language_mock = AsyncMock()

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewOrchestrator",
        lambda: fake_orchestrator,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewMemoryEngine",
        fake_memory_engine_factory,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.initialize_chat_matcher",
        matcher_mock,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.fetch_study_and_questions_with_translations_async",
        fetch_mock,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.set_participant_language_async",
        set_language_mock,
    )

    session = ChatInterviewSession(
        session_id="chat_init_mock_001",
        participant_id="participant_001",
        participant_language="en",
    )

    await session.initialize()

    assert session.status == "active"
    assert session.study is not None
    assert session.study["id"] == "mock-study-001"
    assert len(session.questions) == 3
    assert session.agent is not None
    assert session.participant_language == "en"
    assert session.orchestrator is fake_orchestrator
    assert session.matcher is not None
    assert session.interview_context is not None
    assert session.interview_context.study_id == "mock-study-001"
    assert session.interview_context.total_questions == 3

    # Supabase path should not be touched in mock mode
    fetch_mock.assert_not_awaited()
    set_language_mock.assert_not_awaited()

    # Matcher should still initialize
    matcher_mock.assert_awaited_once()

    # Callback setters should be wired synchronously
    memory_engine.set_context_update_callback.assert_called_once()
    fake_orchestrator._branching_engine.set_prompt_update_callback.assert_called_once()


@pytest.mark.asyncio
async def test_initialize_rejects_mock_mode_in_production(monkeypatch) -> None:
    """
    Mock mode must not be allowed in production.
    """
    monkeypatch.setenv("CHAT_INTERVIEW_USE_MOCK_DATA", "true")
    monkeypatch.setenv("ENVIRONMENT", "production")

    session = ChatInterviewSession(
        session_id="chat_init_prod_guard",
        participant_id="participant_001",
        participant_language="en",
    )

    with pytest.raises(RuntimeError, match="cannot run in production"):
        await session.initialize()


@pytest.mark.asyncio
async def test_initialize_uses_supabase_path_when_mock_mode_disabled(monkeypatch) -> None:
    """
    With mock mode disabled, initialize() should:
    - optionally persist selected language
    - fetch study/questions/agent from Supabase helper
    """
    monkeypatch.setenv("CHAT_INTERVIEW_USE_MOCK_DATA", "false")

    study = {
        "id": "study_real_001",
        "title": "Real Study",
        "goal": "Understand booking experience",
        "context": "Travel booking research",
        "language": "en",
        "endMessage": "Thanks for participating.",
    }
    questions = [
        {
            "id": "q1",
            "question": "Tell me about the last time you booked travel.",
            "translated_question": None,
            "presentation_mode": "IN_DEPTH_ANSWER",
            "question_type": "OPEN_ENDED",
            "question_type_configuration": {},
            "branching_rules": [],
        }
    ]
    agent = {
        "tone": "professional",
        "confidence": "high",
        "instructions": "Be concise and neutral.",
    }

    fake_orchestrator = FakeOrchestrator()
    memory_engine = FakeMemoryEngine()

    fetch_mock = AsyncMock(return_value=(study, questions, agent, "en"))
    set_language_mock = AsyncMock()
    matcher_mock = AsyncMock(return_value=DummyMatcher())

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewOrchestrator",
        lambda: fake_orchestrator,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewMemoryEngine",
        lambda: memory_engine,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.fetch_study_and_questions_with_translations_async",
        fetch_mock,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.set_participant_language_async",
        set_language_mock,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.initialize_chat_matcher",
        matcher_mock,
    )

    session = ChatInterviewSession(
        session_id="chat_init_real_001",
        participant_id="participant_001",
        participant_language="en",
    )

    await session.initialize()

    set_language_mock.assert_awaited_once_with(
        participant_id="participant_001",
        language="en",
    )
    fetch_mock.assert_awaited_once_with("participant_001")
    matcher_mock.assert_awaited_once()

    assert session.status == "active"
    assert session.study == study
    assert session.questions == questions
    assert session.agent == agent
    assert session.participant_language == "en"
    assert "Real Study" in session.base_prompt
    assert "text chat" in session.base_prompt.lower()

    memory_engine.set_context_update_callback.assert_called_once()
    fake_orchestrator._branching_engine.set_prompt_update_callback.assert_called_once()


@pytest.mark.asyncio
async def test_initialize_builds_prompt_and_context_correctly(monkeypatch) -> None:
    """
    initialize() should build the base prompt and shared InterviewContext
    from loaded study metadata.
    """
    monkeypatch.setenv("CHAT_INTERVIEW_USE_MOCK_DATA", "false")

    study = {
        "id": "study_prompt_001",
        "title": "Prompt Study",
        "goal": "Collect insights",
        "context": "Chat interview validation",
        "language": "en",
        "endMessage": "Done.",
    }
    questions = [
        {
            "id": "q1",
            "question": "Question one",
            "translated_question": None,
            "presentation_mode": "SHORT_ANSWER",
            "question_type": "OPEN_ENDED",
            "question_type_configuration": {},
            "branching_rules": [],
        }
    ]
    agent = {
        "tone": "friendly",
        "confidence": "medium",
        "instructions": "Ask one question at a time.",
    }

    fake_orchestrator = FakeOrchestrator()
    memory_engine = FakeMemoryEngine()

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewOrchestrator",
        lambda: fake_orchestrator,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.InterviewMemoryEngine",
        lambda: memory_engine,
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.fetch_study_and_questions_with_translations_async",
        AsyncMock(return_value=(study, questions, agent, "en")),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.set_participant_language_async",
        AsyncMock(),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.initialize_chat_matcher",
        AsyncMock(return_value=DummyMatcher()),
    )

    session = ChatInterviewSession(
        session_id="chat_init_prompt_001",
        participant_id="participant_001",
        participant_language="en",
    )

    await session.initialize()

    assert "Prompt Study" in session.base_prompt
    assert "Collect insights" in session.base_prompt
    assert "Chat interview validation" in session.base_prompt
    assert "text chat" in session.base_prompt.lower()

    assert session.interview_context is not None
    assert session.interview_context.study_id == "study_prompt_001"
    assert session.interview_context.study_language == "en"
    assert session.interview_context.participant_language == "en"
    assert session.interview_context.participant_id == "participant_001"
    assert session.interview_context.total_questions == 1


@pytest.mark.asyncio
async def test_initialize_sets_failed_status_when_study_or_agent_missing(monkeypatch) -> None:
    """
    If the loader returns no study or no agent, initialize() should fail and
    mark the session as failed.
    """
    monkeypatch.setenv("CHAT_INTERVIEW_USE_MOCK_DATA", "false")

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.fetch_study_and_questions_with_translations_async",
        AsyncMock(return_value=(None, None, None, None)),
    )
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.set_participant_language_async",
        AsyncMock(),
    )

    session = ChatInterviewSession(
        session_id="chat_init_failed_001",
        participant_id="participant_001",
        participant_language="en",
    )

    with pytest.raises(RuntimeError, match="Failed to initialize"):
        await session.initialize()

    assert session.status == "failed"
