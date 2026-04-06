"""
Tests for SentimentEngine — covers provider success path, fallback path, and
get_full_report() timeline schema.
"""

import os
import sys
from unittest.mock import AsyncMock, patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convo_backend.analyze.engines.base import InterviewContext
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


class FakeProvider:
    def __init__(self, response: str | Exception):
        self._response = response
        self.calls = []

    async def generate_text(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self._response, Exception):
            raise self._response
        return self._response


# ---------------------------------------------------------------------------
# Provider success path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_provider_success_stores_result_in_context():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '{"label":"positive","score":0.6,"confidence":0.85}'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=2)

    result = await engine.process_user_speech(
        "I really enjoyed using this product a lot",
        ctx,
    )

    assert result.success is True
    assert result.data["label"] == "positive"
    assert result.data["question_index"] == 2
    assert "used_fallback" not in result.data
    assert len(ctx.sentiment_history) == 1
    assert ctx.sentiment_history[0].question_index == 2
    assert 2 in ctx.question_sentiments
    assert len(ctx.question_sentiments[2]) == 1


@pytest.mark.asyncio
async def test_provider_success_timeline_has_required_fields():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '{"label":"neutral","score":0.0,"confidence":0.5}'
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


@pytest.mark.asyncio
async def test_provider_success_requests_structured_json():
    engine = SentimentEngine()
    provider = FakeProvider(
        '{"label":"positive","score":0.6,"confidence":0.85}'
    )
    engine._provider = provider
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    await engine.process_user_speech(
        "I really enjoyed using this product a lot",
        ctx,
    )

    assert len(provider.calls) == 1
    call = provider.calls[0]
    assert call["response_format"] == {"type": "json_object"}


# ---------------------------------------------------------------------------
# Parsing robustness
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_provider_success_parses_uppercase_json_fence():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '```JSON\n{"label":"positive","score":0.4,"confidence":0.8}\n```'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech(
        "This was a good experience overall and I liked it",
        ctx,
    )

    assert result.success is True
    assert result.data["label"] == "positive"
    assert result.data["confidence"] == pytest.approx(0.8, abs=0.01)
    assert result.data.get("used_fallback") is not True


@pytest.mark.asyncio
async def test_provider_success_parses_json_with_leading_prose():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        'Here is the result:\n{"label":"negative","score":-0.4,"confidence":0.7}'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech(
        "This experience was frustrating and confusing",
        ctx,
    )

    assert result.success is True
    assert result.data["label"] == "negative"
    assert result.data["confidence"] == pytest.approx(0.7, abs=0.01)
    assert result.data.get("used_fallback") is not True


# ---------------------------------------------------------------------------
# Fallback path (provider raises an exception)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_fallback_stores_result_in_context():
    engine = SentimentEngine()
    engine._provider = FakeProvider(Exception("rate limit"))
    engine._initialized = True
    ctx = _make_context(q_idx=3)

    result = await engine.process_user_speech(
        "This was absolutely great, wonderful experience",
        ctx,
    )

    assert result.success is True, "Fallback path must return success=True"
    assert result.data.get("used_fallback") is True
    assert len(ctx.sentiment_history) == 1
    assert ctx.sentiment_history[0].question_index == 3
    assert 3 in ctx.question_sentiments
    assert len(ctx.question_sentiments[3]) == 1


@pytest.mark.asyncio
async def test_fallback_result_appears_in_timeline():
    engine = SentimentEngine()
    engine._provider = FakeProvider(Exception("connection error"))
    engine._initialized = True
    ctx = _make_context(q_idx=2)

    await engine.process_user_speech(
        "I love how great and wonderful everything was with this",
        ctx,
    )

    report = engine.get_full_report(ctx)
    assert len(report["timeline"]) == 1
    entry = report["timeline"][0]
    assert "question_index" in entry
    assert "confidence" in entry
    assert entry["question_index"] == 2


@pytest.mark.asyncio
async def test_double_fallback_returns_failure():
    """If both provider AND local fallback fail, return success=False."""
    engine = SentimentEngine()
    engine._provider = FakeProvider(Exception("provider down"))
    engine._initialized = True
    ctx = _make_context()

    with patch.object(engine, "_analyze_local_fallback", side_effect=Exception("local failed")):
        result = await engine.process_user_speech(
            "Some utterance that is long enough to pass the length check",
            ctx,
        )

    assert result.success is False
    assert len(ctx.sentiment_history) == 0


# ---------------------------------------------------------------------------
# No-provider path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_provider_uses_local_fallback_and_stores():
    engine = SentimentEngine()
    engine._provider = None
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech(
        "I love this product, it is amazing and wonderful to use",
        ctx,
    )

    assert result.success is True
    assert result.data.get("used_fallback") is True
    assert len(ctx.sentiment_history) == 1
    assert ctx.sentiment_history[0].question_index == 1


# ---------------------------------------------------------------------------
# Short text skip
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_short_text_skipped():
    engine = SentimentEngine()
    engine._provider = None
    engine._initialized = True
    ctx = _make_context()

    result = await engine.process_user_speech("ok", ctx)
    assert result.success is True
    assert result.data.get("skipped") is True
    assert len(ctx.sentiment_history) == 0


@pytest.mark.asyncio
async def test_provider_result_is_dampened_for_weak_short_positive_answer():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '{"label":"very_positive","score":0.9,"confidence":0.95}'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech("It is okay, I guess", ctx)

    assert result.success is True
    assert result.data["score"] < 0.5
    assert result.data["confidence"] < 0.8
    assert result.data["label"] in {"neutral", "positive"}


@pytest.mark.asyncio
async def test_provider_result_remains_strong_for_clear_detailed_positive_answer():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '{"label":"very_positive","score":0.9,"confidence":0.95}'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=1)

    result = await engine.process_user_speech(
        "I love the chatbot because it is accurate, helpful, and makes my thesis work much easier.",
        ctx,
    )

    assert result.success is True
    assert result.data["score"] >= 0.65
    assert result.data["confidence"] >= 0.75


@pytest.mark.asyncio
async def test_provider_result_becomes_neutral_when_no_lexical_sentiment_signal():
    engine = SentimentEngine()
    engine._provider = FakeProvider(
        '{"label":"very_positive","score":0.9,"confidence":0.95}'
    )
    engine._initialized = True
    ctx = _make_context(q_idx=2)

    result = await engine.process_user_speech(
        "I used the feature twice last week for my literature review.",
        ctx,
    )

    assert result.success is True
    assert result.data["label"] == "neutral"
    assert abs(result.data["score"]) < 0.5
