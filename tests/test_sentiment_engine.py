"""
Tests for SentimentEngine — covers OpenAI success path, fallback path, and
get_full_report() timeline schema.
"""

import asyncio
import sys
import os
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convo_backend.analyze.engines.base import (
    InterviewContext,
    SentimentLabel,
    SentimentResult,
)
from src.convo_backend.analyze.engines.sentiment_engine import SentimentEngine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_context(q_idx: int = 1) -> InterviewContext:
    ctx = InterviewContext(
        study_id="s1",
        total_questions=3,
        current_question_index=q_idx,
    )
    ctx.question_order = [1, 2, 3]
    return ctx


def _make_openai_response(label: str = "positive", score: float = 0.7, confidence: float = 0.9):
    """Return a minimal mock that looks like an openai ChatCompletion response."""
    import json
    choice = MagicMock()
    choice.message.content = json.dumps({"label": label, "score": score, "confidence": confidence})
    resp = MagicMock()
    resp.choices = [choice]
    return resp


# ---------------------------------------------------------------------------
# OpenAI success path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_openai_success_stores_result_in_context():
    engine = SentimentEngine()
    engine._client = AsyncMock()
    engine._client.chat.completions.create = AsyncMock(
        return_value=_make_openai_response("positive", 0.6, 0.85)
    )
    engine._initialized = True
    ctx = _make_context(q_idx=2)

    result = await engine.process_user_speech("I really enjoyed using this product a lot", ctx)

    assert result.success is True
    assert result.data["label"] == "positive"
    assert result.data["question_index"] == 2
    assert len(ctx.sentiment_history) == 1
    assert ctx.sentiment_history[0].question_index == 2
    assert 2 in ctx.question_sentiments
    assert len(ctx.question_sentiments[2]) == 1


@pytest.mark.asyncio
async def test_openai_success_timeline_has_required_fields():
    engine = SentimentEngine()
    engine._client = AsyncMock()
    engine._client.chat.completions.create = AsyncMock(
        return_value=_make_openai_response("neutral", 0.0, 0.5)
    )
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    await engine.process_user_speech("It was okay I suppose, not much to say", ctx)

    report = engine.get_full_report(ctx)
    assert len(report["timeline"]) == 1
    entry = report["timeline"][0]
    assert "question_index" in entry, "timeline entry missing question_index"
    assert "confidence" in entry, "timeline entry missing confidence"
    assert entry["question_index"] == 1
    assert entry["confidence"] == pytest.approx(0.5, abs=0.01)


# ---------------------------------------------------------------------------
# Fallback path (OpenAI raises an exception)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fallback_stores_result_in_context():
    engine = SentimentEngine()
    engine._client = AsyncMock()
    engine._client.chat.completions.create = AsyncMock(
        side_effect=Exception("rate limit")
    )
    engine._initialized = True
    ctx = _make_context(q_idx=3)

    result = await engine.process_user_speech(
        "This was absolutely great, wonderful experience", ctx
    )

    assert result.success is True, "Fallback path must return success=True"
    assert result.data.get("used_fallback") is True
    # Result must be stored in context
    assert len(ctx.sentiment_history) == 1, "Fallback result must be appended to sentiment_history"
    assert ctx.sentiment_history[0].question_index == 3
    assert 3 in ctx.question_sentiments
    assert len(ctx.question_sentiments[3]) == 1


@pytest.mark.asyncio
async def test_fallback_result_appears_in_timeline():
    engine = SentimentEngine()
    engine._client = AsyncMock()
    engine._client.chat.completions.create = AsyncMock(
        side_effect=Exception("connection error")
    )
    engine._initialized = True
    ctx = _make_context(q_idx=2)

    await engine.process_user_speech(
        "I love how great and wonderful everything was with this", ctx
    )

    report = engine.get_full_report(ctx)
    assert len(report["timeline"]) == 1
    entry = report["timeline"][0]
    assert "question_index" in entry
    assert "confidence" in entry
    assert entry["question_index"] == 2


@pytest.mark.asyncio
async def test_double_fallback_returns_failure():
    """If both OpenAI AND local fallback fail, return success=False."""
    engine = SentimentEngine()
    engine._client = AsyncMock()
    engine._client.chat.completions.create = AsyncMock(side_effect=Exception("openai down"))
    engine._initialized = True

    ctx = _make_context()

    # Patch the local fallback to also raise
    with patch.object(engine, "_analyze_local_fallback", side_effect=Exception("local failed")):
        result = await engine.process_user_speech(
            "Some utterance that is long enough to pass the length check", ctx
        )

    assert result.success is False
    assert len(ctx.sentiment_history) == 0  # Nothing should be stored


# ---------------------------------------------------------------------------
# No-client path (initialized without OpenAI)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_client_uses_local_fallback_and_stores():
    engine = SentimentEngine()
    engine._client = None  # No OpenAI client
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech(
        "I love this product, it is amazing and wonderful to use", ctx
    )

    assert result.success is True
    assert len(ctx.sentiment_history) == 1
    assert ctx.sentiment_history[0].question_index == 1


# ---------------------------------------------------------------------------
# Short text skip
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_short_text_skipped():
    engine = SentimentEngine()
    engine._client = None
    engine._initialized = True
    ctx = _make_context()

    result = await engine.process_user_speech("ok", ctx)
    assert result.success is True
    assert result.data.get("skipped") is True
    assert len(ctx.sentiment_history) == 0
