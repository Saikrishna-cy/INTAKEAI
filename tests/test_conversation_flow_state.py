import asyncio

import pytest

from convo_backend.agent_runtime.agent.flow_state import (
    ConversationPhase,
    ConversationStateMachine,
    OwnedTaskRegistry,
    compute_agent_detection_exclusions,
    looks_like_follow_up_prompt,
)


def test_follow_up_blocks_transition_and_nudge_until_resolved():
    flow = ConversationStateMachine()

    flow.start_main_question(2)
    flow.main_question_delivered(2)
    assert flow.allows_nudge(2) is True

    assert flow.register_follow_up(prompt_key="followup-1", parent_question=2) is True
    assert flow.phase == ConversationPhase.WAITING_FOR_FOLLOWUP_RESPONSE
    assert flow.follow_up_parent == 2
    assert flow.allows_nudge(2) is False
    assert flow.allows_main_transition(3) is False

    assert flow.resolve_follow_up("Here is the example you asked for.") is True
    assert flow.follow_up_parent is None
    assert flow.phase == ConversationPhase.EVALUATING_RESPONSE
    assert flow.allows_nudge(2) is True
    assert flow.allows_main_transition(3) is True


def test_closing_and_cleanup_are_terminal():
    flow = ConversationStateMachine()
    flow.start_main_question(3)
    flow.main_question_delivered(3)

    flow.begin_closing()
    assert flow.is_terminal is True
    assert flow.allows_nudge(3) is False
    assert flow.allows_main_transition(4) is False

    flow.begin_cleanup()
    assert flow.phase == ConversationPhase.CLEANING_UP
    flow.finish_cleanup()
    assert flow.phase == ConversationPhase.CLOSED


def test_follow_up_heuristic_detects_elaboration_prompt():
    text = "Thanks for that feedback. Could you share a bit more about how you'd like those improvements to work?"
    assert looks_like_follow_up_prompt(text) is True


def test_follow_up_heuristic_does_not_misclassify_main_question():
    text = "Have you encountered any difficulties while using Convo v3?"
    assert looks_like_follow_up_prompt(text) is False


def test_follow_up_heuristic_detects_clarification_question():
    text = "When you say tone and accuracy, do you mean the responses feel more natural?"
    assert looks_like_follow_up_prompt(text) is True


def test_follow_up_heuristic_detects_stand_out_prompt():
    text = "And what makes the chat bots stand out as the most useful feature for you?"
    assert looks_like_follow_up_prompt(text) is True


def test_response_retry_only_allowed_while_agent_should_be_speaking():
    flow = ConversationStateMachine()

    assert flow.allows_response_retry() is True

    flow.start_main_question(2)
    assert flow.allows_response_retry() is True

    flow.main_question_delivered(2)
    assert flow.allows_response_retry() is False

    assert flow.register_follow_up(prompt_key="followup-2", parent_question=2) is True
    assert flow.allows_response_retry() is False

    flow.begin_transition()
    assert flow.allows_response_retry() is True


def test_detection_exclusions_keep_smart_skipped_questions_matchable():
    already_asked = {1, 2}
    branch_skipped = {5}
    smart_skipped = {4}

    excluded = compute_agent_detection_exclusions(
        already_asked=already_asked,
        branch_skipped=branch_skipped,
    )

    assert excluded == {1, 2, 5}
    assert smart_skipped.isdisjoint(excluded)


@pytest.mark.asyncio
async def test_owned_task_registry_cancels_and_awaits_pending_tasks():
    registry = OwnedTaskRegistry()
    cancelled = asyncio.Event()

    async def sleeper():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    task = registry.create_task(sleeper(), name="sleeper")
    assert task is not None
    await asyncio.sleep(0)

    results = await registry.cancel_and_wait(timeout=1.0)

    assert cancelled.is_set()
    assert len(results) == 1
    assert isinstance(results[0], asyncio.CancelledError)


@pytest.mark.asyncio
async def test_owned_task_registry_rejects_new_tasks_after_close():
    registry = OwnedTaskRegistry()
    registry.close()

    async def noop():
        return None

    task = registry.create_task(noop(), name="noop")
    assert task is None
