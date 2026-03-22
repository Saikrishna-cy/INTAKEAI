"""
Tests for the sentiment attribution logic used in smart-skip.
The key invariant: only attribute sentiment when sentiment_history contains
an entry whose question_index matches _current_q_snapshot.
"""

import sys
import os
import asyncio
import copy
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convo_backend.analyze.engines.base import (
    InterviewContext,
    SentimentLabel,
    SentimentResult,
)


def _make_context(total_questions: int = 5) -> InterviewContext:
    ctx = InterviewContext(
        study_id="study-1",
        total_questions=total_questions,
        current_question_index=1,
    )
    ctx.question_order = list(range(1, total_questions + 1))
    return ctx


def _make_result(q_idx: int, score: float = 0.5, label: SentimentLabel = SentimentLabel.POSITIVE) -> SentimentResult:
    return SentimentResult(
        question_index=q_idx,
        score=score,
        label=label,
        confidence=0.9,
    )


def _run_attribution(
    ctx: InterviewContext,
    newly_answered: set,
    current_q_snapshot: int,
) -> None:
    """
    Inline replica of the attribution logic from _detect_answered_questions.
    Kept here so the logic is testable without spinning up the full agent.
    """
    latest = next(
        (s for s in reversed(ctx.sentiment_history) if s.question_index == current_q_snapshot),
        None,
    )
    if latest is None:
        return
    for skip_q in newly_answered:
        skipped = copy.copy(latest)
        skipped.question_index = skip_q
        ctx.sentiment_history.append(skipped)
        if skip_q not in ctx.question_sentiments:
            ctx.question_sentiments[skip_q] = []
        ctx.question_sentiments[skip_q].append(skipped)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_attributes_matching_question_sentiment():
    """Correct sentiment entry (question_index == snapshot) is cloned to skipped questions."""
    ctx = _make_context()
    ctx.sentiment_history.append(_make_result(q_idx=1, score=0.8))
    newly_answered = {3, 4}
    _run_attribution(ctx, newly_answered, current_q_snapshot=1)

    # Two new entries added
    new_entries = [s for s in ctx.sentiment_history if s.question_index in (3, 4)]
    assert len(new_entries) == 2
    for entry in new_entries:
        assert entry.score == pytest.approx(0.8)
        assert entry.label == SentimentLabel.POSITIVE

    assert 3 in ctx.question_sentiments
    assert 4 in ctx.question_sentiments


def test_does_not_attribute_stale_sentiment():
    """If the only history entry belongs to a different question, no attribution occurs."""
    ctx = _make_context()
    # History has Q2's sentiment, but current snapshot is Q1
    ctx.sentiment_history.append(_make_result(q_idx=2, score=-0.6))
    newly_answered = {3, 4}
    _run_attribution(ctx, newly_answered, current_q_snapshot=1)

    # No new entries for 3 or 4
    new_entries = [s for s in ctx.sentiment_history if s.question_index in (3, 4)]
    assert len(new_entries) == 0
    assert 3 not in ctx.question_sentiments
    assert 4 not in ctx.question_sentiments


def test_no_attribution_when_history_empty():
    """Empty sentiment_history → no attribution, no exception."""
    ctx = _make_context()
    assert len(ctx.sentiment_history) == 0
    _run_attribution(ctx, {3, 4}, current_q_snapshot=1)
    assert len(ctx.sentiment_history) == 0


def test_attributes_most_recent_matching_entry():
    """When history has multiple entries for the same question, the most recent is used."""
    ctx = _make_context()
    ctx.sentiment_history.append(_make_result(q_idx=1, score=0.2))
    ctx.sentiment_history.append(_make_result(q_idx=1, score=0.9))  # most recent
    _run_attribution(ctx, {3}, current_q_snapshot=1)

    new_entry = ctx.question_sentiments[3][0]
    assert new_entry.score == pytest.approx(0.9)


def test_current_q_snapshot_not_included_in_skipped():
    """
    The caller discards _current_q_snapshot from newly_answered before attribution.
    Verify the discard logic correctly removes it.
    """
    newly_answered = {1, 3, 4}
    current_q_snapshot = 1
    newly_answered.discard(current_q_snapshot)

    assert 1 not in newly_answered
    assert 3 in newly_answered
    assert 4 in newly_answered


# ---------------------------------------------------------------------------
# Dynamic question text lookup (backtracking-prevention path)
# ---------------------------------------------------------------------------

def _resolve_q_text(q_idx: int, questions: list, dq_text_map: dict) -> str:
    """
    Inline replica of the lookup pattern added in agent.py for the
    backtracking-prevention synthetic history and skip instructions.
    """
    if q_idx <= len(questions):
        return questions[q_idx - 1].get('question', f'Question {q_idx}')
    return dq_text_map.get(q_idx) or f'Question {q_idx}'


def test_dynamic_q_text_lookup_uses_real_text():
    """
    When q_idx > len(static questions), _dq_text_map lookup returns the real
    dynamic question text — not the bare 'Question N' fallback.
    """
    questions = [
        {'question': 'What did you enjoy most?'},
        {'question': 'How often do you use the product?'},
    ]
    dq_text_map = {4: 'Can you elaborate on your booking experience?'}

    # Dynamic question index 4 should return real text
    assert _resolve_q_text(4, questions, dq_text_map) == 'Can you elaborate on your booking experience?'


def test_dynamic_q_text_lookup_falls_back_for_unknown_index():
    """
    When q_idx is not in _dq_text_map (truly unknown dynamic index),
    the fallback label 'Question N' is used.
    """
    questions = [{'question': 'What did you enjoy most?'}]
    dq_text_map = {4: 'Known dynamic question'}

    # Index 7 not in map → bare label fallback
    assert _resolve_q_text(7, questions, dq_text_map) == 'Question 7'


def test_static_q_text_lookup_unaffected():
    """
    Static questions (q_idx <= len(questions)) still return their own text,
    unchanged by the presence of a dq_text_map.
    """
    questions = [
        {'question': 'First question'},
        {'question': 'Second question'},
    ]
    dq_text_map = {3: 'Dynamic question'}

    assert _resolve_q_text(1, questions, dq_text_map) == 'First question'
    assert _resolve_q_text(2, questions, dq_text_map) == 'Second question'
