from __future__ import annotations

import asyncio
import inspect
import re
import time
from dataclasses import dataclass
from enum import Enum
from typing import Awaitable, Coroutine


class ConversationPhase(str, Enum):
    IDLE = "idle"
    ASKING_MAIN_QUESTION = "asking_main_question"
    WAITING_FOR_PARTICIPANT = "waiting_for_participant"
    ASKING_FOLLOWUP = "asking_followup"
    WAITING_FOR_FOLLOWUP_RESPONSE = "waiting_for_followup_response"
    EVALUATING_RESPONSE = "evaluating_response"
    TRANSITIONING_TO_NEXT = "transitioning_to_next"
    CLOSING = "closing"
    CLEANING_UP = "cleaning_up"
    CLOSED = "closed"


@dataclass
class FollowUpState:
    parent_question: int
    prompt_key: str
    asked_at: float
    resolved_at: float | None = None
    resolution_text: str | None = None

    @property
    def resolved(self) -> bool:
        return self.resolved_at is not None


class ConversationStateMachine:
    """Single-writer flow state for the realtime interview loop."""

    def __init__(self) -> None:
        self.phase = ConversationPhase.IDLE
        self.current_question: int | None = None
        self.active_follow_up: FollowUpState | None = None
        self.last_transition_at: float = time.monotonic()

    @property
    def follow_up_parent(self) -> int | None:
        if self.active_follow_up is None or self.active_follow_up.resolved:
            return None
        return self.active_follow_up.parent_question

    @property
    def is_follow_up_active(self) -> bool:
        return self.follow_up_parent is not None

    @property
    def is_terminal(self) -> bool:
        return self.phase in {
            ConversationPhase.CLOSING,
            ConversationPhase.CLEANING_UP,
            ConversationPhase.CLOSED,
        }

    def start_main_question(self, question_num: int) -> None:
        self.current_question = question_num
        self.active_follow_up = None
        self.phase = ConversationPhase.ASKING_MAIN_QUESTION
        self.last_transition_at = time.monotonic()

    def main_question_delivered(self, question_num: int | None = None) -> None:
        if question_num is not None:
            self.current_question = question_num
        self.phase = ConversationPhase.WAITING_FOR_PARTICIPANT

    def register_follow_up(self, *, prompt_key: str, parent_question: int | None = None) -> bool:
        if self.is_terminal:
            return False
        parent = parent_question or self.current_question
        if parent is None:
            return False
        self.current_question = parent
        self.active_follow_up = FollowUpState(
            parent_question=parent,
            prompt_key=prompt_key,
            asked_at=time.monotonic(),
        )
        self.phase = ConversationPhase.WAITING_FOR_FOLLOWUP_RESPONSE
        self.last_transition_at = self.active_follow_up.asked_at
        return True

    def resolve_follow_up(self, response_text: str | None = None) -> bool:
        if self.active_follow_up is None or self.active_follow_up.resolved:
            return False
        self.active_follow_up.resolved_at = time.monotonic()
        self.active_follow_up.resolution_text = response_text
        self.phase = ConversationPhase.EVALUATING_RESPONSE
        self.last_transition_at = self.active_follow_up.resolved_at
        return True

    def begin_response_evaluation(self) -> None:
        if not self.is_terminal:
            self.phase = ConversationPhase.EVALUATING_RESPONSE

    def begin_transition(self) -> None:
        if not self.is_terminal:
            self.phase = ConversationPhase.TRANSITIONING_TO_NEXT
            self.last_transition_at = time.monotonic()

    def begin_closing(self) -> None:
        if self.phase not in {ConversationPhase.CLEANING_UP, ConversationPhase.CLOSED}:
            self.phase = ConversationPhase.CLOSING
            self.active_follow_up = None

    def begin_cleanup(self) -> None:
        self.phase = ConversationPhase.CLEANING_UP
        self.active_follow_up = None

    def finish_cleanup(self) -> None:
        self.phase = ConversationPhase.CLOSED
        self.active_follow_up = None

    def allows_main_transition(self, detected_question: int | None) -> bool:
        if detected_question is None or self.is_terminal:
            return False
        if self.is_follow_up_active:
            return detected_question == self.current_question
        return True

    def allows_nudge(self, answered_question: int) -> bool:
        if self.is_terminal:
            return False
        if self.current_question != answered_question:
            return False
        if self.follow_up_parent == answered_question:
            return False
        return self.phase not in {
            ConversationPhase.ASKING_MAIN_QUESTION,
            ConversationPhase.ASKING_FOLLOWUP,
            ConversationPhase.TRANSITIONING_TO_NEXT,
        }

    def allows_response_retry(self) -> bool:
        """Allow transport retries only while the agent is expected to speak."""
        if self.is_terminal:
            return False
        return self.phase in {
            ConversationPhase.IDLE,
            ConversationPhase.ASKING_MAIN_QUESTION,
            ConversationPhase.ASKING_FOLLOWUP,
            ConversationPhase.TRANSITIONING_TO_NEXT,
            ConversationPhase.CLOSING,
        }


class OwnedTaskRegistry:
    """Tracks agent-owned tasks so cleanup can cancel and await them deterministically."""

    def __init__(self) -> None:
        self._tasks: set[asyncio.Task] = set()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    def track(self, task: asyncio.Task | None) -> asyncio.Task | None:
        if task is None:
            return None
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def create_task(
        self,
        coro: Coroutine | Awaitable,
        *,
        name: str | None = None,
    ) -> asyncio.Task | None:
        if self._closed:
            if inspect.iscoroutine(coro):
                coro.close()
            return None
        task = asyncio.create_task(coro, name=name)
        return self.track(task)

    def pending(self, *, exclude_current: bool = True) -> list[asyncio.Task]:
        current = asyncio.current_task()
        tasks = []
        for task in list(self._tasks):
            if task.done():
                continue
            if exclude_current and task is current:
                continue
            tasks.append(task)
        return tasks

    async def cancel_and_wait(self, *, timeout: float = 5.0) -> list[object]:
        self._closed = True
        pending = self.pending()
        for task in pending:
            task.cancel()
        if not pending:
            return []
        try:
            return await asyncio.wait_for(
                asyncio.gather(*pending, return_exceptions=True),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            return []

    def close(self) -> None:
        self._closed = True


def compute_agent_detection_exclusions(
    *,
    already_asked: set[int],
    branch_skipped: set[int],
) -> set[int]:
    """Questions excluded from agent-speech matching.

    Smart-skipped questions are intentionally NOT excluded. If the agent asks one
    anyway, we want to detect the actual question and recover, not remap it onto
    the nearest remaining unanswered question.
    """
    return set(already_asked) | set(branch_skipped)


def looks_like_follow_up_prompt(text: str) -> bool:
    """
    Conservative lexical fallback for follow-up prompts when semantic detection
    fails. These prompts usually acknowledge the prior answer and ask the
    participant to elaborate, clarify, or provide an example.
    """
    normalized = " ".join((text or "").casefold().split())
    if not normalized:
        return False

    follow_up_cues = (
        "tell me more",
        "could you tell me more",
        "can you tell me more",
        "share a bit more",
        "share more",
        "say a bit more",
        "say more",
        "could you expand",
        "can you expand",
        "expand on that",
        "elaborate",
        "could you elaborate",
        "can you elaborate",
        "give me an example",
        "give an example",
        "for example",
        "what do you mean",
        "what makes you say",
        "why is that",
        "how so",
        "in what way",
        "could you clarify",
        "can you clarify",
        "could you share a bit more",
        "can you share a bit more",
        "how would you like",
        "what would you like",
        "when you say",
        "do you mean",
        "what makes",
        "stand out as",
        "stand out",
        "please share any challenges",
        "even small ones",
        "what could be improved",
    )
    acknowledgement_cues = (
        "thanks for that",
        "that's helpful",
        "that is helpful",
        "that's interesting",
        "that is interesting",
        "good to hear",
        "got it",
        "i see",
        "understood",
    )

    if any(cue in normalized for cue in follow_up_cues):
        return True
    if any(cue in normalized for cue in acknowledgement_cues):
        return any(cue in normalized for cue in follow_up_cues)

    return bool(re.search(r"\b(could|can|would)\s+you\b", normalized)) and "?" in text
