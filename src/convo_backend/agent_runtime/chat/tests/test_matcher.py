"""
Tests for chat matcher wrapper helpers.

These tests verify:
- matcher initialization wrapper calls the singleton async initializer correctly
- Smart Skip wrapper delegates correctly
- dynamic question registration works when supported
- registration is safely skipped when unsupported
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from convo_backend.agent_runtime.chat.matcher import (
    detect_preanswered_questions,
    initialize_chat_matcher,
    register_dynamic_question,
)


@pytest.mark.asyncio
async def test_initialize_chat_matcher_delegates_to_singleton_async(monkeypatch) -> None:
    """
    initialize_chat_matcher() should call the underlying async matcher factory
    with the expected arguments and return its matcher instance.
    """
    fake_matcher = object()
    factory_mock = AsyncMock(return_value=fake_matcher)

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.matcher.get_semantic_matcher_enhanced_async",
        factory_mock,
    )

    questions = [
        {"question": "Question one"},
        {"question": "Question two"},
    ]

    result = await initialize_chat_matcher(
        questions=questions,
        participant_language="en",
        study_language="en",
        precomputed_embeddings=[[0.1, 0.2], [0.3, 0.4]],
    )

    assert result is fake_matcher
    factory_mock.assert_awaited_once_with(
        questions=questions,
        similarity_threshold=0.65,
        participant_language="en",
        study_language="en",
        precomputed_embeddings=[[0.1, 0.2], [0.3, 0.4]],
    )


@pytest.mark.asyncio
async def test_initialize_chat_matcher_uses_default_threshold_when_not_overridden(monkeypatch) -> None:
    """
    The wrapper should use the module's default similarity threshold for initialization.
    """
    fake_matcher = object()
    factory_mock = AsyncMock(return_value=fake_matcher)

    monkeypatch.setattr(
        "convo_backend.agent_runtime.chat.matcher.get_semantic_matcher_enhanced_async",
        factory_mock,
    )

    result = await initialize_chat_matcher(
        questions=[{"question": "Q1"}],
        participant_language="en",
        study_language="fr",
    )

    assert result is fake_matcher
    assert factory_mock.await_args.kwargs["similarity_threshold"] == 0.65
    assert factory_mock.await_args.kwargs["participant_language"] == "en"
    assert factory_mock.await_args.kwargs["study_language"] == "fr"


@pytest.mark.asyncio
async def test_detect_preanswered_questions_delegates_to_matcher() -> None:
    """
    detect_preanswered_questions() should call matcher.detect_answered_questions(...)
    and return its result unchanged.
    """
    detect_mock = AsyncMock(return_value={2, 4})

    class FakeMatcher:
        detect_answered_questions = detect_mock

    result = await detect_preanswered_questions(
        matcher=FakeMatcher(),
        user_text="I already answered those topics.",
        exclude_indices={1, 3},
        threshold=0.55,
    )

    assert result == {2, 4}
    detect_mock.assert_awaited_once_with(
        user_speech="I already answered those topics.",
        exclude_indices={1, 3},
        threshold=0.55,
    )


@pytest.mark.asyncio
async def test_detect_preanswered_questions_returns_empty_set_when_matcher_missing_method() -> None:
    """
    If a matcher object does not implement detect_answered_questions, the wrapper
    should safely return an empty set.
    """
    class FakeMatcher:
        pass

    result = await detect_preanswered_questions(
        matcher=FakeMatcher(),
        user_text="Hello",
        exclude_indices=set(),
        threshold=0.55,
    )

    assert result == set()


@pytest.mark.asyncio
async def test_register_dynamic_question_calls_matcher_when_supported() -> None:
    """
    register_dynamic_question() should delegate to add_dynamic_question() when available.
    """
    add_mock = AsyncMock()

    class FakeMatcher:
        add_dynamic_question = add_mock

    await register_dynamic_question(
        matcher=FakeMatcher(),
        question_text="What would you improve first?",
        question_index=5,
    )

    add_mock.assert_awaited_once_with("What would you improve first?", 5)


@pytest.mark.asyncio
async def test_register_dynamic_question_is_noop_when_matcher_lacks_support() -> None:
    """
    If the matcher does not support dynamic question registration, the wrapper
    should safely do nothing.
    """
    class FakeMatcher:
        pass

    await register_dynamic_question(
        matcher=FakeMatcher(),
        question_text="Dynamic follow-up question",
        question_index=6,
    )


@pytest.mark.asyncio
async def test_register_dynamic_question_is_noop_for_none_matcher() -> None:
    """
    A None matcher should be treated as a no-op for registration.
    """
    await register_dynamic_question(
        matcher=None,
        question_text="Dynamic follow-up question",
        question_index=6,
    )