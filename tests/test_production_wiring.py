"""
Production wiring tests for dynamic question registration and smart-skip detection.

Unlike tests/test_dynamic_registration.py and tests/test_smart_skip_attribution.py
(which test inline logic replicas), these tests exercise the actual production closures
inside run_multimodal_agent by running the real agent code with mocked external
dependencies.

Test 1: _on_branch_update is wired correctly to the branching engine and calls
        matcher.add_dynamic_question with the real dynamic question text.

Test 2: on_user_speech_committed is registered on the multimodal agent and its
        background task reaches _llm_detect_answered_questions (module-level function).
"""

from __future__ import annotations

import asyncio
import sys
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ---------------------------------------------------------------------------
# Shared fakes
# ---------------------------------------------------------------------------

class _FakeBranchingEngine:
    """
    Minimal branching engine that stores the prompt_update_callback registered
    by _on_branch_update so tests can invoke the real production closure.
    """
    name = "branching"
    stored_callback = None

    def set_prompt_update_callback(self, cb):
        _FakeBranchingEngine.stored_callback = cb

    def get_questions_to_skip(self):
        return set()


class _FakeOrchestrator:
    """
    Minimal orchestrator substitute for wiring tests.
    - Stores _on_branch_update via _FakeBranchingEngine
    - get_dynamic_questions() returns _dynamic_qs (mutated per-test at runtime)
    - on_user_speech returns [] instantly (avoids real OpenAI/local-model calls)
    """
    # Class-level so tests can mutate it at runtime after agent starts
    _dynamic_qs: list = []

    def __init__(self):
        self._branching = _FakeBranchingEngine()
        _FakeBranchingEngine.stored_callback = None  # reset for each test

    def register_engine(self, engine):
        pass

    def set_data_channel_callback(self, cb):
        pass

    def get_engine(self, name):
        # Return None for "sentiment" — _llm_client will be None, but the spy
        # is still awaited because AsyncMock replaces the whole function.
        return self._branching if name == "branching" else None

    async def initialize(self, *args, **kwargs):
        pass

    async def on_user_speech(self, text, *args, **kwargs):
        # No-op: avoids SentimentEngine → OpenAI 401 → local HuggingFace path
        return []

    def get_questions_to_skip(self):
        return set()

    def get_dynamic_questions(self):
        return _FakeOrchestrator._dynamic_qs[:]

    async def shutdown(self):
        pass


# ---------------------------------------------------------------------------
# Shared fixtures (mirrors test_agent_integration.py)
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_env_vars(monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "wss://test.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "test_api_key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "test_api_secret")
    monkeypatch.setenv("AZURE_ACCOUNT_NAME", "test_account")
    monkeypatch.setenv("AZURE_KEY", "test_key")
    monkeypatch.setenv("AZURE_CONTAINER_NAME", "test_container")
    monkeypatch.setenv("SUPABASE_URL", "https://test.supabase.co")
    monkeypatch.setenv("SUPABASE_KEY", "test_supabase_key")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")
    monkeypatch.setenv("EGRESS_ENABLED", "false")


@pytest.fixture
def mock_livekit_imports():
    with patch("agent.api"):
        with patch("agent.rtc"):
            with patch("agent.cli"):
                with patch("agent.JobContext"):
                    with patch("agent.MultimodalAgent") as mock_multimodal:
                        mock_agent_instance = MagicMock()
                        mock_agent_instance.sessions = []
                        mock_agent_instance.on = MagicMock()
                        mock_agent_instance.start = MagicMock()
                        mock_agent_instance.stop = AsyncMock()
                        mock_multimodal.return_value = mock_agent_instance
                        yield mock_agent_instance


@pytest.fixture
def mock_openai():
    with patch("agent.openai.realtime.RealtimeModel") as mock_model:
        mock_instance = MagicMock()
        mock_instance.sessions = [MagicMock()]
        mock_model.return_value = mock_instance
        yield mock_instance


@pytest.fixture
def mock_supabase_wiring():
    """
    Supabase + matcher + tracking mock for wiring tests.
    All external I/O is stubbed so tests exercise only the production wiring.

    get_or_create_question_embeddings is mocked because it makes real Supabase
    network calls inside initialize_matcher_async, blocking matcher init.
    """
    mock_study = {
        "id": "test_study",
        "name": "Test Study",
        "language": "en",
    }
    mock_questions = [
        {"question": "Test question 1?", "order": 1, "id": "q1-uuid"},
        {"question": "Test question 2?", "order": 2, "id": "q2-uuid"},
    ]
    mock_agent = {"name": "Test Agent", "voice": "nova"}
    mock_fetch_async = AsyncMock(
        return_value=(mock_study, mock_questions, mock_agent, "en")
    )
    with patch("agent.create_client"):
        with patch("agent.warmup_models", AsyncMock()):
            with patch(
                # Prevent real Supabase embedding lookup inside initialize_matcher_async
                "agent.get_or_create_question_embeddings",
                AsyncMock(return_value=(None, "mock_provider", "mock_model")),
            ):
                with patch(
                    "convo_backend.analyze.semantic_matching.matcher_singleton_universal"
                    ".get_semantic_matcher_enhanced_async",
                    AsyncMock(return_value=MagicMock()),
                ):
                    with patch(
                        "agent.fetch_study_and_questions_with_translations_async",
                        mock_fetch_async,
                    ):
                        with patch("agent.QuestionTracker.send_tracking_event", AsyncMock()):
                            yield mock_fetch_async


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_branch_update_callback_calls_matcher_with_real_text(
    mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase_wiring
):
    """
    The actual _on_branch_update closure in run_multimodal_agent must:
    1. Be registered as the branching engine's prompt_update_callback (wiring check)
    2. When called after a new dynamic question is added to the orchestrator, call
       matcher.add_dynamic_question with the real question text — not a bare label

    Key subtlety: _FakeOrchestrator._dynamic_qs starts EMPTY so the post-init
    catch-up loop inside initialize_matcher_async sees nothing. The dynamic question
    is only added AFTER matcher init, simulating a real branch firing mid-interview.
    """
    named_matcher = MagicMock()
    named_matcher.add_dynamic_question = MagicMock(return_value=None)

    # Start with no dynamic questions — prevents post-init catch-up from pre-registering
    _FakeOrchestrator._dynamic_qs = []

    mock_ctx = MagicMock()
    mock_ctx.room.local_participant.publish_data = AsyncMock()
    mock_participant = MagicMock()
    mock_participant.identity = "wiring_branch_test"

    from agent import run_multimodal_agent

    agent_task = None
    try:
        with patch("agent.InterviewOrchestrator", _FakeOrchestrator):
            with patch(
                "convo_backend.analyze.semantic_matching.matcher_singleton_universal"
                ".get_semantic_matcher_enhanced_async",
                AsyncMock(return_value=named_matcher),
            ):
                agent_task = asyncio.create_task(
                    run_multimodal_agent(mock_ctx, mock_participant, 0)
                )
                # Wait for agent startup and matcher initialisation
                await asyncio.sleep(0.25)

                assert _FakeBranchingEngine.stored_callback is not None, (
                    "_on_branch_update should have been registered as the "
                    "branching engine prompt_update_callback by run_multimodal_agent"
                )

                # Simulate a branching rule firing: add a NEW dynamic question now
                # (post-init, so it was NOT pre-registered by the catch-up loop)
                _FakeOrchestrator._dynamic_qs = [
                    {
                        "_dynamic_index": 4,
                        "question": "Tell me about your experience with delays.",
                    }
                ]

                # Invoke the REAL production _on_branch_update closure
                await _FakeBranchingEngine.stored_callback("## Branch: follow-up question")

                # The closure must call add_dynamic_question with the real question text
                named_matcher.add_dynamic_question.assert_called_once_with(
                    "Tell me about your experience with delays.", 4
                )
    finally:
        _FakeOrchestrator._dynamic_qs = []
        if agent_task is not None:
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass


@pytest.mark.asyncio
async def test_user_speech_handler_wired_and_calls_llm_detection(
    mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase_wiring
):
    """
    on_user_speech_committed must be registered on the multimodal agent, and
    when invoked it must create a background task that awaits the module-level
    _llm_detect_answered_questions function.

    This verifies the real wiring chain:
      handler registered → task created → _llm_detect_answered_questions awaited
    not just that the detection algorithm logic is correct in isolation.

    _FakeOrchestrator.on_user_speech returns [] instantly (avoids SentimentEngine
    calling OpenAI with the test API key, which would trigger a slow local-model
    fallback and block the detection task).
    """
    mock_ctx = MagicMock()
    mock_ctx.room.local_participant.publish_data = AsyncMock()
    mock_participant = MagicMock()
    mock_participant.identity = "wiring_speech_test"

    from agent import run_multimodal_agent

    llm_detect_spy = AsyncMock(return_value=[])

    agent_task = None
    try:
        with patch("agent.InterviewOrchestrator", _FakeOrchestrator):
            with patch("agent._llm_detect_answered_questions", llm_detect_spy):
                agent_task = asyncio.create_task(
                    run_multimodal_agent(mock_ctx, mock_participant, 0)
                )
                # Wait for handler registration and matcher init
                await asyncio.sleep(0.2)

                # Find the user_speech_committed handler from mock agent's .on() calls
                speech_handler = None
                for c in mock_livekit_imports.on.call_args_list:
                    if c.args and c.args[0] == "user_speech_committed":
                        speech_handler = c.args[1]
                        break

                assert speech_handler is not None, (
                    "on_user_speech_committed should be registered on the multimodal agent"
                )

                # Invoke the real production handler
                msg = MagicMock()
                msg.content = "I usually book flights online about three weeks in advance."
                speech_handler(msg)

                # Let the background detection task run
                # (_FakeOrchestrator.on_user_speech is instant, so no slow engine delay)
                await asyncio.sleep(0.2)

                # The real _llm_detect_answered_questions must have been awaited,
                # proving the full production task chain executed
                assert llm_detect_spy.await_count >= 1, (
                    "_llm_detect_answered_questions should be awaited inside the real "
                    "_detect_answered_questions task (not an inline replica)"
                )
    finally:
        _FakeOrchestrator._dynamic_qs = []
        if agent_task is not None:
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass


@pytest.mark.asyncio
async def test_skip_instructions_contain_real_dynamic_text(
    mock_env_vars, mock_livekit_imports, mock_openai, mock_supabase_wiring
):
    """
    _detect_answered_questions must use real dynamic question text — not the bare
    'Question N' fallback — when building skip instructions and synthetic history.

    The fix under test: _dq_text_map is built from orchestrator.get_dynamic_questions()
    inside _detect_answered_questions. For question indices > len(static questions),
    the text must come from that map, not from the "Question {n}" label.

    Exercises the real production closure via:
      on_user_speech_committed → _detect_answered_questions task →
        _llm_detect_answered_questions (patched → [4], a dynamic index) →
          Site A: conversation.item.create content contains real text
          Site B: session_update instructions contain real text
    """
    # Dynamic question must be present from the start (needed for _dq_text_map lookup
    # inside _detect_answered_questions when newly_answered = {4})
    _FakeOrchestrator._dynamic_qs = [
        {"_dynamic_index": 4, "question": "Tell me about your experience with delays."}
    ]

    # Make the session awaitable so _push_llm_instructions and Site A don't error out
    mock_openai.sessions[0].session_update = AsyncMock()
    mock_openai.sessions[0].conversation.item.create = AsyncMock()

    mock_ctx = MagicMock()
    mock_ctx.room.local_participant.publish_data = AsyncMock()
    mock_participant = MagicMock()
    mock_participant.identity = "wiring_skip_text_test"

    from agent import run_multimodal_agent

    # LLM says dynamic question 4 was already answered by the participant
    llm_detect_spy = AsyncMock(return_value=[4])

    agent_task = None
    try:
        with patch("agent.InterviewOrchestrator", _FakeOrchestrator):
            with patch("agent._llm_detect_answered_questions", llm_detect_spy):
                agent_task = asyncio.create_task(
                    run_multimodal_agent(mock_ctx, mock_participant, 0)
                )
                await asyncio.sleep(0.25)

                speech_handler = None
                for c in mock_livekit_imports.on.call_args_list:
                    if c.args and c.args[0] == "user_speech_committed":
                        speech_handler = c.args[1]
                        break

                assert speech_handler is not None, (
                    "on_user_speech_committed should be registered on the multimodal agent"
                )

                msg = MagicMock()
                msg.content = "I had some delays on my last trip."
                speech_handler(msg)

                # Allow the detection task to run through to _push_llm_instructions
                await asyncio.sleep(0.3)

                # Collect all text pushed to the LLM session (Site B: session_update)
                all_text = ""
                for call in mock_openai.sessions[0].session_update.call_args_list:
                    chunk = call.kwargs.get("instructions") or (
                        call.args[0] if call.args else ""
                    )
                    all_text += str(chunk)

                # Fallback: also check Site A (conversation.item.create synthetic history)
                if not all_text:
                    for call in mock_openai.sessions[0].conversation.item.create.call_args_list:
                        all_text += str(call)

                assert "Tell me about your experience with delays" in all_text, (
                    "Skip instructions must contain the real dynamic question text. "
                    "_dq_text_map lookup in _detect_answered_questions is broken or missing."
                )
                assert "Question 4" not in all_text, (
                    "Skip instructions must not fall back to the bare 'Question N' label "
                    "for dynamic questions."
                )
    finally:
        _FakeOrchestrator._dynamic_qs = []
        if agent_task is not None:
            agent_task.cancel()
            try:
                await agent_task
            except asyncio.CancelledError:
                pass
