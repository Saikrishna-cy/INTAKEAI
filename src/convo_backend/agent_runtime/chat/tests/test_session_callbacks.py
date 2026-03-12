"""
Tests for ChatInterviewSession internal callback handlers.

These tests verify:
- memory context replacement
- branch context appending
- dynamic matcher registration
- duplicate dynamic registration prevention
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.session import ChatInterviewSession


@pytest.mark.asyncio
async def test_on_memory_update_replaces_memory_context_string() -> None:
    """
    _on_memory_update() should replace the stored memory context with the latest
    stripped string.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_memory_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session._memory_ctx_string = "old memory"

    await session._on_memory_update("  new memory block  ")

    assert session._memory_ctx_string == "new memory block"


@pytest.mark.asyncio
async def test_on_memory_update_handles_empty_string() -> None:
    """
    _on_memory_update() should normalize falsy/empty input to an empty string.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_memory_002",
        participant_id="participant_001",
        participant_language="en",
    )

    session._memory_ctx_string = "previous value"

    await session._on_memory_update("   ")

    assert session._memory_ctx_string == ""


@pytest.mark.asyncio
async def test_on_branch_update_appends_instruction_block() -> None:
    """
    _on_branch_update() should append the incoming branch instruction text,
    preserving prior branch context.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_branch_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session._branch_ctx_string = "Existing branch block"

    await session._on_branch_update("New branch block")

    assert session._branch_ctx_string == "Existing branch block\n\nNew branch block"


@pytest.mark.asyncio
async def test_on_branch_update_ignores_blank_instruction() -> None:
    """
    Blank branch updates should not modify existing branch context.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_branch_002",
        participant_id="participant_001",
        participant_language="en",
    )

    session._branch_ctx_string = "Existing branch block"

    await session._on_branch_update("   ")

    assert session._branch_ctx_string == "Existing branch block"


@pytest.mark.asyncio
async def test_on_branch_update_registers_new_dynamic_questions(monkeypatch) -> None:
    """
    When branch updates occur and dynamic questions exist, the session should
    register each new dynamic question with the matcher exactly once.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_dynamic_001",
        participant_id="participant_001",
        participant_language="en",
    )

    register_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.register_dynamic_question",
        register_mock,
    )

    session.matcher = object()
    session.interview_context = SimpleNamespace(
        dynamic_questions=[
            {
                "_dynamic_index": 4,
                "question": "What made that especially frustrating?",
            },
            {
                "_dynamic_index": 5,
                "question": "Can you give a concrete example?",
            },
        ]
    )

    await session._on_branch_update("Branch rule fired")

    assert session._branch_ctx_string == "Branch rule fired"
    assert session._registered_dynamic_question_indices == {4, 5}

    assert register_mock.await_count == 2
    register_mock.assert_any_await(
        matcher=session.matcher,
        question_text="What made that especially frustrating?",
        question_index=4,
    )
    register_mock.assert_any_await(
        matcher=session.matcher,
        question_text="Can you give a concrete example?",
        question_index=5,
    )


@pytest.mark.asyncio
async def test_on_branch_update_skips_duplicate_dynamic_registration(monkeypatch) -> None:
    """
    A dynamic question already registered once should not be registered again
    on later branch updates.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_dynamic_002",
        participant_id="participant_001",
        participant_language="en",
    )

    register_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.register_dynamic_question",
        register_mock,
    )

    session.matcher = object()
    session._registered_dynamic_question_indices.add(4)
    session.interview_context = SimpleNamespace(
        dynamic_questions=[
            {
                "_dynamic_index": 4,
                "question": "Already registered follow-up question",
            }
        ]
    )

    await session._on_branch_update("Branch update text")

    register_mock.assert_not_awaited()
    assert session._registered_dynamic_question_indices == {4}


@pytest.mark.asyncio
async def test_on_branch_update_returns_early_without_context_or_matcher(monkeypatch) -> None:
    """
    If matcher or interview_context is missing, the method should still append
    branch text but should not attempt registration.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_dynamic_003",
        participant_id="participant_001",
        participant_language="en",
    )

    register_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.register_dynamic_question",
        register_mock,
    )

    session.matcher = None
    session.interview_context = None

    await session._on_branch_update("Branch text only")

    assert session._branch_ctx_string == "Branch text only"
    register_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_on_branch_update_skips_invalid_dynamic_question_entries(monkeypatch) -> None:
    """
    Dynamic question entries missing index or text should be ignored safely.
    """
    session = ChatInterviewSession(
        session_id="chat_callbacks_dynamic_004",
        participant_id="participant_001",
        participant_language="en",
    )

    register_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.register_dynamic_question",
        register_mock,
    )

    session.matcher = object()
    session.interview_context = SimpleNamespace(
        dynamic_questions=[
            {"_dynamic_index": None, "question": "Missing index"},
            {"_dynamic_index": 6, "question": "   "},
            {"question": "Missing index field entirely"},
        ]
    )

    await session._on_branch_update("Branch update")

    register_mock.assert_not_awaited()
    assert session._registered_dynamic_question_indices == set()