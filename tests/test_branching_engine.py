"""
Tests for BranchingEngine — covers _apply_rule() guards, prompt state consistency,
and add_questions dict handling.
"""

import asyncio
import sys
import os
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convo_backend.analyze.engines.base import (
    BranchCondition,
    BranchConditionType,
    BranchRule,
    InterviewContext,
)
from src.convo_backend.analyze.engines.branching_engine import BranchingEngine


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_context(total: int = 5, current_q: int = 2) -> InterviewContext:
    ctx = InterviewContext(
        study_id="s1",
        total_questions=total,
        current_question_index=current_q,
    )
    ctx.question_order = list(range(1, total + 1))
    return ctx


def _make_rule(
    rule_id: str = "r1",
    source: int = 2,
    skip: list = None,
    add: list = None,
    goto: int = None,
) -> BranchRule:
    return BranchRule(
        rule_id=rule_id,
        source_question_index=source,
        conditions=[
            BranchCondition(condition_type=BranchConditionType.KEYWORD_PRESENT, keywords=["test"])
        ],
        skip_questions=skip or [],
        add_questions=[dict(q) for q in (add or [])],  # defensive copy
        goto_question=goto,
    )


def _make_condition_rule(rule_id: str, source: int, conditions: list[BranchCondition]) -> BranchRule:
    return BranchRule(
        rule_id=rule_id,
        source_question_index=source,
        conditions=conditions,
    )


# ---------------------------------------------------------------------------
# Self-skip guard
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_self_skip_is_ignored():
    engine = BranchingEngine()
    ctx = _make_context(current_q=2)
    rule = _make_rule(source=2, skip=[2, 3])  # Q2 is the source — should be filtered out

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    await engine._apply_rule(rule, ctx)

    # Q2 must NOT be in skipped set
    assert 2 not in ctx.questions_skipped_by_branch
    # Q3 should still be skipped
    assert 3 in ctx.questions_skipped_by_branch

    # Prompt must only mention Q3, not Q2
    assert captured_instructions, "Callback should have been called"
    prompt = captured_instructions[0]
    assert "Q3" in prompt
    assert "Q2" not in prompt


# ---------------------------------------------------------------------------
# Invalid goto (already asked)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_goto_already_asked_is_ignored():
    engine = BranchingEngine()
    ctx = _make_context(current_q=2)
    ctx.questions_asked.add(4)  # Q4 already asked
    rule = _make_rule(source=2, goto=4)

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    original_order = list(ctx.question_order)
    await engine._apply_rule(rule, ctx)

    # Order should be unchanged
    assert ctx.question_order == original_order

    # Prompt must NOT mention goto Q4
    assert captured_instructions
    prompt = captured_instructions[0]
    assert "question 4" not in prompt.lower()


# ---------------------------------------------------------------------------
# Valid goto
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_goto_valid_target_applied_and_in_prompt():
    engine = BranchingEngine()
    ctx = _make_context(total=5, current_q=2)
    rule = _make_rule(source=2, goto=5)

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    await engine._apply_rule(rule, ctx)

    # Q5 should now be immediately after Q2 in the order
    pos_2 = ctx.question_order.index(2)
    pos_5 = ctx.question_order.index(5)
    assert pos_5 == pos_2 + 1

    # Prompt must mention the goto
    assert captured_instructions
    assert "5" in captured_instructions[0]


# ---------------------------------------------------------------------------
# add_questions — dict items
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_add_questions_dict_items_applied():
    engine = BranchingEngine()
    ctx = _make_context(total=3, current_q=1)
    rule = _make_rule(source=1, add=[{"question": "Can you elaborate?"}])

    await engine._apply_rule(rule, ctx)

    assert len(ctx.dynamic_questions) == 1
    dq = ctx.dynamic_questions[0]
    assert dq["question"] == "Can you elaborate?"
    assert "_dynamic_index" in dq
    assert dq["_inserted_by_rule"] == "r1"
    # Dynamic index should be in question_order
    assert dq["_dynamic_index"] in ctx.question_order


@pytest.mark.asyncio
async def test_add_questions_appear_in_prompt():
    engine = BranchingEngine()
    ctx = _make_context(total=3, current_q=1)
    rule = _make_rule(source=1, add=[{"question": "How did that make you feel?"}])

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    await engine._apply_rule(rule, ctx)

    assert captured_instructions
    assert "How did that make you feel?" in captured_instructions[0]


# ---------------------------------------------------------------------------
# Prompt reflects only applied actions (not rejected ones)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_prompt_excludes_rejected_self_skip():
    """When a self-skip is rejected, it must not appear in the LLM prompt."""
    engine = BranchingEngine()
    ctx = _make_context(current_q=3)
    # Rule tries to skip Q3 (self) and Q4. Only Q4 should be applied.
    rule = _make_rule(source=3, skip=[3, 4])

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    await engine._apply_rule(rule, ctx)

    prompt = captured_instructions[0]
    assert "Q4" in prompt
    assert "Q3" not in prompt


@pytest.mark.asyncio
async def test_prompt_excludes_rejected_goto():
    """When a goto is rejected (already completed), it must not appear in the prompt."""
    engine = BranchingEngine()
    ctx = _make_context(current_q=1)
    ctx.questions_completed.add(3)  # Q3 already completed
    rule = _make_rule(source=1, goto=3)

    captured_instructions = []

    async def capture(instruction: str):
        captured_instructions.append(instruction)

    engine.set_prompt_update_callback(capture)
    await engine._apply_rule(rule, ctx)

    prompt = captured_instructions[0]
    # The prompt body should be essentially empty (just the header/footer markers)
    assert "question 3" not in prompt.lower()


# ---------------------------------------------------------------------------
# No callback — should not crash
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_no_callback_does_not_crash():
    engine = BranchingEngine()
    ctx = _make_context(current_q=1)
    rule = _make_rule(source=1, skip=[2])

    # No callback registered — must not raise
    await engine._apply_rule(rule, ctx)
    assert 2 in ctx.questions_skipped_by_branch


# ---------------------------------------------------------------------------
# _build_branch_instruction unit tests
# ---------------------------------------------------------------------------

def test_build_instruction_all_empty_produces_valid_block():
    engine = BranchingEngine()
    instruction = engine._build_branch_instruction([], [], None)
    assert "---" in instruction


def test_build_instruction_skip_only():
    engine = BranchingEngine()
    instruction = engine._build_branch_instruction([3, 5], [], None)
    assert "Q3" in instruction
    assert "Q5" in instruction
    assert "question" not in instruction.lower() or "removed" in instruction.lower()


def test_build_instruction_add_only():
    engine = BranchingEngine()
    instruction = engine._build_branch_instruction([], [{"question": "Tell me more?"}], None)
    assert "Tell me more?" in instruction


def test_build_instruction_goto_only():
    engine = BranchingEngine()
    instruction = engine._build_branch_instruction([], [], 7)
    assert "7" in instruction


def test_build_instruction_combined():
    engine = BranchingEngine()
    instruction = engine._build_branch_instruction(
        [2],
        [{"question": "Can you clarify?"}],
        4,
    )
    assert "Q2" in instruction
    assert "Can you clarify?" in instruction
    assert "4" in instruction


@pytest.mark.asyncio
async def test_sentiment_condition_uses_current_question_not_stale_previous_sentiment():
    engine = BranchingEngine()
    ctx = _make_context(total=4, current_q=2)
    ctx.current_sentiment = None
    ctx.question_sentiments[1] = []
    ctx.question_sentiments[2] = []

    from src.convo_backend.analyze.engines.base import SentimentLabel, SentimentResult

    ctx.question_sentiments[1].append(
        SentimentResult(label=SentimentLabel.NEGATIVE, score=-0.8, confidence=0.9, question_index=1)
    )
    ctx.current_sentiment = ctx.question_sentiments[1][-1]
    ctx.branch_rules = [
        _make_condition_rule(
            "sent_below",
            2,
            [BranchCondition(condition_type=BranchConditionType.SENTIMENT_BELOW, threshold=-0.2)],
        )
    ]

    result = await engine.process_user_speech("This answer is factual and plain.", ctx)

    assert result.success is True
    assert result.data["rules_triggered"] == []


@pytest.mark.asyncio
async def test_completeness_condition_can_trigger_branching():
    engine = BranchingEngine()
    ctx = _make_context(total=4, current_q=2)
    ctx.answer_completeness_scores[2] = 0.15
    ctx.branch_rules = [
        _make_condition_rule(
            "need_probe",
            2,
            [BranchCondition(condition_type=BranchConditionType.ANSWER_COMPLETENESS_BELOW, threshold=0.2)],
        )
    ]

    result = await engine.process_user_speech("short answer", ctx)

    assert result.success is True
    assert result.data["rules_triggered"] == ["need_probe"]


@pytest.mark.asyncio
async def test_smart_skip_condition_can_trigger_branching():
    engine = BranchingEngine()
    ctx = _make_context(total=4, current_q=2)
    ctx.questions_skipped_by_user.update({4})
    ctx.branch_rules = [
        _make_condition_rule(
            "skip_seen",
            2,
            [BranchCondition(condition_type=BranchConditionType.SMART_SKIP_DETECTED)],
        )
    ]

    result = await engine.process_user_speech("I already answered the rating earlier.", ctx)

    assert result.success is True
    assert result.data["rules_triggered"] == ["skip_seen"]
