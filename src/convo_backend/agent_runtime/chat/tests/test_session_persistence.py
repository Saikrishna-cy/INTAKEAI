"""
Tests for ChatInterviewSession transcript payload building and persistence.

These tests verify:
- transcript payload shape
- mock mode persistence bypass
- non-mock persistence delegation
- complete vs active status propagation
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.models import ChatMessage
from convo_backend.agent_runtime.chat.session import ChatInterviewSession


def test_build_transcript_payload_returns_expected_shape() -> None:
    """
    _build_transcript_payload() should return a normalized transcript-like
    structure suitable for storage in studies_participant_responses.transcript.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_payload_001",
        participant_id="participant_001",
        participant_language="en",
    )

    session.study = {"id": "study_001"}
    session.status = "active"
    session.participant_language = "en"
    session.messages = [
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
            meta={"source": "text_input"},
        ),
    ]

    payload = session._build_transcript_payload()

    assert payload == {
        "interview_mode": "chat",
        "participant_id": "participant_001",
        "study_id": "study_001",
        "participant_language": "en",
        "status": "active",
        "messages": [
            {
                "speaker": "assistant",
                "text": "Question one",
                "timestamp": 1710000000.0,
                "meta": {"type": "main_question", "question_index": 1},
            },
            {
                "speaker": "participant",
                "text": "My answer",
                "timestamp": 1710000001.0,
                "meta": {"source": "text_input"},
            },
        ],
    }


def test_build_transcript_payload_handles_missing_study_id() -> None:
    """
    If no study is loaded yet, the payload should still build with an empty study_id.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_payload_002",
        participant_id="participant_001",
        participant_language="en",
    )

    session.study = None
    session.status = "active"
    session.participant_language = "en"
    session.messages = []

    payload = session._build_transcript_payload()

    assert payload["study_id"] == ""
    assert payload["participant_id"] == "participant_001"
    assert payload["messages"] == []


@pytest.mark.asyncio
async def test_persist_transcript_snapshot_skips_in_mock_mode(monkeypatch) -> None:
    """
    In mock mode, persistence should be skipped entirely.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_mock_001",
        participant_id="participant_001",
        participant_language="en",
    )
    session._use_mock_data = True

    save_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.save_chat_transcript_async",
        save_mock,
    )

    await session._persist_transcript_snapshot()

    save_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_persist_transcript_snapshot_calls_storage_for_active_session(monkeypatch) -> None:
    """
    In non-mock mode, persistence should call save_chat_transcript_async() with
    the built transcript payload and active status.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_active_001",
        participant_id="participant_001",
        participant_language="en",
    )
    session._use_mock_data = False
    session.status = "active"
    session.study = {"id": "study_001"}
    session.participant_language = "en"
    session.messages = [
        ChatMessage(
            role="assistant",
            content="Question one",
            timestamp=1710000000.0,
            meta={"type": "main_question", "question_index": 1},
        )
    ]

    save_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.save_chat_transcript_async",
        save_mock,
    )

    await session._persist_transcript_snapshot()

    save_mock.assert_awaited_once()
    kwargs = save_mock.await_args.kwargs

    assert kwargs["participant_id"] == "participant_001"
    assert kwargs["participant_language"] == "en"
    assert kwargs["status"] == "active"
    assert kwargs["is_complete"] is False
    assert kwargs["transcript_payload"]["interview_mode"] == "chat"
    assert kwargs["transcript_payload"]["study_id"] == "study_001"


@pytest.mark.asyncio
async def test_persist_transcript_snapshot_marks_completed_session_complete(monkeypatch) -> None:
    """
    Completed sessions should pass is_complete=True and status='completed'
    to the storage helper.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_completed_001",
        participant_id="participant_001",
        participant_language="en",
    )
    session._use_mock_data = False
    session.status = "completed"
    session.study = {"id": "study_001"}
    session.participant_language = "en"
    session.messages = []

    save_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.save_chat_transcript_async",
        save_mock,
    )

    await session._persist_transcript_snapshot()

    kwargs = save_mock.await_args.kwargs
    assert kwargs["status"] == "completed"
    assert kwargs["is_complete"] is True


@pytest.mark.asyncio
async def test_persist_transcript_snapshot_uses_fallback_language(monkeypatch) -> None:
    """
    If participant_language is unset, persistence should fall back to 'en'.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_lang_001",
        participant_id="participant_001",
        participant_language=None,
    )
    session._use_mock_data = False
    session.status = "active"
    session.study = {"id": "study_001"}
    session.participant_language = None
    session.messages = []

    save_mock = AsyncMock()
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.save_chat_transcript_async",
        save_mock,
    )

    await session._persist_transcript_snapshot()

    kwargs = save_mock.await_args.kwargs
    assert kwargs["participant_language"] == "en"


@pytest.mark.asyncio
async def test_persist_transcript_snapshot_swallows_storage_errors(monkeypatch) -> None:
    """
    Persistence errors should be logged internally and not raised to interrupt
    the live interview flow.
    """
    session = ChatInterviewSession(
        session_id="chat_persist_error_001",
        participant_id="participant_001",
        participant_language="en",
    )
    session._use_mock_data = False
    session.status = "active"
    session.study = {"id": "study_001"}
    session.participant_language = "en"
    session.messages = []

    save_mock = AsyncMock(side_effect=RuntimeError("storage unavailable"))
    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.session.save_chat_transcript_async",
        save_mock,
    )

    # Should not raise
    await session._persist_transcript_snapshot()