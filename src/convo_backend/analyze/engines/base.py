"""
Base engine interface and shared context for modular analysis engines.

InterviewContext is the shared state object that all engines read from and
write to.  Each engine processes events independently and stores its results
in the context so other engines (and the orchestrator) can react.
"""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("convo-engines")


# ---------------------------------------------------------------------------
# Sentiment types
# ---------------------------------------------------------------------------

class SentimentLabel(str, Enum):
    VERY_POSITIVE = "very_positive"
    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    VERY_NEGATIVE = "very_negative"


@dataclass
class SentimentResult:
    """Sentiment analysis result for a single utterance."""
    label: SentimentLabel
    score: float  # -1.0 (very negative) to +1.0 (very positive)
    confidence: float  # 0.0 to 1.0
    utterance_text: str = ""
    speaker: str = ""
    timestamp: float = 0.0
    question_index: int = 0  # Which question this utterance belongs to (1-indexed; 0 = unknown)


# ---------------------------------------------------------------------------
# Branching types
# ---------------------------------------------------------------------------

class BranchConditionType(str, Enum):
    SENTIMENT_BELOW = "sentiment_below"
    SENTIMENT_ABOVE = "sentiment_above"
    KEYWORD_PRESENT = "keyword_present"
    KEYWORD_ABSENT = "keyword_absent"
    ANSWER_LENGTH_SHORT = "answer_length_short"
    ANSWER_LENGTH_LONG = "answer_length_long"
    ANSWER_COMPLETENESS_BELOW = "answer_completeness_below"
    ANSWER_COMPLETENESS_ABOVE = "answer_completeness_above"
    SMART_SKIP_DETECTED = "smart_skip_detected"
    CUSTOM = "custom"


@dataclass
class BranchCondition:
    """A single condition that can trigger a branch."""
    condition_type: BranchConditionType
    threshold: float = 0.0
    keywords: List[str] = field(default_factory=list)
    custom_evaluator: Optional[str] = None  # Name of custom evaluation function


@dataclass
class BranchRule:
    """A branching rule: if conditions are met, modify the question flow."""
    rule_id: str
    source_question_index: int  # Which question triggers this rule (1-indexed)
    conditions: List[BranchCondition]
    condition_logic: str = "AND"  # "AND" or "OR"
    # Actions
    skip_questions: List[int] = field(default_factory=list)  # Questions to skip
    add_questions: List[dict] = field(default_factory=list)  # Follow-up questions to insert
    goto_question: Optional[int] = None  # Jump to specific question
    priority: int = 0  # Higher priority rules evaluated first


# ---------------------------------------------------------------------------
# Engine result
# ---------------------------------------------------------------------------

@dataclass
class EngineResult:
    """Generic result wrapper returned by any engine."""
    engine_name: str
    success: bool
    data: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    processing_time_ms: float = 0.0


# ---------------------------------------------------------------------------
# Interview context (shared state)
# ---------------------------------------------------------------------------

@dataclass
class InterviewContext:
    """
    Shared mutable state for the interview session.

    All engines read from and write to this context. Access is coordinated
    through asyncio locks where needed.
    """
    # Study metadata
    study_id: str = ""
    study_language: str = "en"
    participant_language: str = "en"
    participant_id: str = ""

    # Question state
    questions: List[dict] = field(default_factory=list)
    total_questions: int = 0
    current_question_index: Optional[int] = None  # 1-indexed
    questions_asked: Set[int] = field(default_factory=set)
    questions_completed: Set[int] = field(default_factory=set)
    questions_skipped_by_user: Set[int] = field(default_factory=set)  # Smart skip
    questions_skipped_by_branch: Set[int] = field(default_factory=set)  # Branching
    dynamic_questions: List[dict] = field(default_factory=list)  # Inserted by branching

    # Conversation history
    utterances: List[dict] = field(default_factory=list)  # All utterances
    last_agent_speech: str = ""
    last_user_speech: str = ""

    # Sentiment state (written by SentimentEngine)
    sentiment_history: List[SentimentResult] = field(default_factory=list)
    current_sentiment: Optional[SentimentResult] = None
    question_sentiments: Dict[int, List[SentimentResult]] = field(default_factory=dict)
    overall_sentiment_score: float = 0.0

    # Branching state (written by BranchingEngine)
    branch_rules: List[BranchRule] = field(default_factory=list)
    triggered_rules: List[str] = field(default_factory=list)  # Rule IDs that fired
    question_order: List[int] = field(default_factory=list)  # Dynamic question order

    # Memory (written by InterviewMemoryEngine)
    answer_summaries: Dict[int, str] = field(default_factory=dict)
    answer_completeness_scores: Dict[int, float] = field(default_factory=dict)
    covered_topics: Set[str] = field(default_factory=set)

    # Timing
    interview_start_time: float = field(default_factory=time.time)
    last_activity_time: float = field(default_factory=time.time)

    # Lock for thread-safe access
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    def get_all_skipped(self) -> Set[int]:
        """Return a snapshot union of all skipped questions.

        Copies both source sets before forming the union so callers receive a
        stable set even if BranchingEngine modifies questions_skipped_by_branch
        concurrently (e.g. while iterating the result).
        """
        return self.questions_skipped_by_user.copy() | self.questions_skipped_by_branch.copy()

    def get_next_question_index(self) -> Optional[int]:
        """Determine the next question to ask based on current state.

        Takes consistent snapshots of all three mutable collections before
        evaluating so that a concurrent engine update cannot make different
        questions appear or disappear mid-iteration.
        """
        asked = self.questions_asked.copy()
        skipped = self.get_all_skipped()          # already returns a copy
        order = list(self.question_order)         # snapshot iteration order
        for idx in order:
            if idx not in asked and idx not in skipped:
                return idx
        return None

    def get_question_sentiment_summary(self, question_index: int) -> dict:
        """Get aggregated sentiment for a specific question."""
        sentiments = self.question_sentiments.get(question_index, [])
        if not sentiments:
            return {"avg_score": 0.0, "count": 0, "dominant_label": "neutral"}
        avg = sum(s.score for s in sentiments) / len(sentiments)
        dominant = max(set(s.label for s in sentiments), key=lambda l: sum(1 for s in sentiments if s.label == l))
        return {"avg_score": avg, "count": len(sentiments), "dominant_label": dominant.value}


# ---------------------------------------------------------------------------
# Base engine interface
# ---------------------------------------------------------------------------

class BaseEngine(ABC):
    """Abstract base class for all analysis engines."""

    def __init__(self, name: str):
        self.name = name
        self.logger = logging.getLogger(f"convo-engine-{name}")
        self._initialized = False

    @abstractmethod
    async def initialize(self, context: InterviewContext) -> None:
        """One-time setup. Called before the interview starts."""
        ...

    @abstractmethod
    async def process_agent_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Process agent speech event."""
        ...

    @abstractmethod
    async def process_user_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Process user speech event."""
        ...

    @abstractmethod
    async def shutdown(self) -> None:
        """Clean up resources."""
        ...

    async def safe_process(self, method, text: str, context: InterviewContext) -> EngineResult:
        """Wrapper that catches exceptions and returns error EngineResult."""
        start = time.time()
        try:
            result = await method(text, context)
            result.processing_time_ms = (time.time() - start) * 1000
            return result
        except Exception as e:
            self.logger.error(f"[{self.name}] Error: {e}", exc_info=True)
            return EngineResult(
                engine_name=self.name,
                success=False,
                error=str(e),
                processing_time_ms=(time.time() - start) * 1000,
            )
