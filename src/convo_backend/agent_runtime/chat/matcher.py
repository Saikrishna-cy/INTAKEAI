"""
Matcher integration helpers for Chat Interview Mode.

Purpose
-------
The chat runtime should be able to use semantic matching features such as:
- Smart Skip detection (participant already answered future questions)
- dynamic question registration for branching follow-ups

But session.py should not depend directly on matcher singleton internals.
This module provides a thin, testable wrapper around matcher initialization
and matcher feature calls.
"""

from __future__ import annotations

import logging
from typing import Any, Optional, Sequence

from convo_backend.analyze.semantic_matching.matcher_singleton_universal import (
    get_semantic_matcher_enhanced_async,
)

logger = logging.getLogger("convo-chat-matcher")


async def initialize_chat_matcher(
    questions: list[dict],
    participant_language: str,
    study_language: str,
    precomputed_embeddings: Optional[list[list[float]]] = None,
):
    """
    Initialize the semantic matcher for chat interviews.

    This wraps the existing matcher singleton entrypoint so the chat session
    layer does not need to know about provider selection, singleton caching,
    or universal-vs-local matcher differences.

    Parameters
    ----------
    questions : list[dict]
        Question list to register in the matcher.

    participant_language : str
        Language the participant will use in the interview.

    study_language : str
        Language the source study questions are written in.

    precomputed_embeddings : list[list[float]] | None, default=None
        Optional embeddings prepared elsewhere. When provided, the matcher
        may reuse them instead of recomputing embeddings.

    Returns
    -------
    Any
        Matcher instance returned by get_semantic_matcher_enhanced_async(...).

    Notes
    -----
    The actual matcher object may be:
    - the local enhanced matcher
    - the provider-agnostic universal matcher

    The caller should treat the result as an opaque matcher object.
    """
    logger.info(
        f"[ChatMatcher] Initializing matcher: participant_language='{participant_language}', "
        f"study_language='{study_language}', questions={len(questions)}"
    )

    matcher = await get_semantic_matcher_enhanced_async(
        questions=questions,
        similarity_threshold=0.65,
        participant_language=participant_language,
        study_language=study_language,
        precomputed_embeddings=precomputed_embeddings,
    )

    logger.info("[ChatMatcher] Matcher initialized successfully")
    return matcher


async def detect_preanswered_questions(
    matcher,
    user_text: str,
    exclude_indices: set[int],
    threshold: float = 0.55,
) -> set[int]:
    """
    Detect which future questions the participant has already answered.

    This is the Smart Skip helper for chat mode.

    Parameters
    ----------
    matcher : Any
        Matcher instance returned by initialize_chat_matcher(...).

    user_text : str
        Participant message text to analyze.

    exclude_indices : set[int]
        Questions that should already be ignored, such as:
        - already asked questions
        - questions previously skipped
        - branch-skipped questions

    threshold : float, default=0.55
        Matching threshold for Smart Skip detection.

    Returns
    -------
    set[int]
        Set of question indices that appear to have already been answered.

    Behavior
    --------
    - Returns an empty set if the text is empty.
    - Returns an empty set if the matcher does not support
      detect_answered_questions(...).
    """
    if not user_text or not user_text.strip():
        return set()

    if matcher is None:
        logger.debug("[ChatMatcher] No matcher available for Smart Skip")
        return set()

    if not hasattr(matcher, "detect_answered_questions"):
        logger.debug(
            "[ChatMatcher] Matcher does not support detect_answered_questions; returning empty set"
        )
        return set()

    try:
        logger.info(
            f"[ChatMatcher] Running Smart Skip detection: "
            f"matcher={type(matcher).__name__}, "
            f"text_len={len(user_text.strip())}, "
            f"exclude_indices={sorted(exclude_indices)}, "
            f"threshold={threshold:.2f}"
        )
        matched = await matcher.detect_answered_questions(
            user_text,
            exclude_indices=exclude_indices,
            threshold=threshold,
        )

        if not matched:
            logger.info(
                f"[ChatMatcher] Smart Skip found no pre-answered questions "
                f"(exclude_indices={sorted(exclude_indices)}, threshold={threshold:.2f})"
            )
            return set()

        result = set(matched)
        logger.info(f"[ChatMatcher] Smart Skip detected pre-answered questions: {sorted(result)}")
        return result

    except Exception as exc:
        logger.warning(f"[ChatMatcher] Smart Skip detection failed: {exc}")
        return set()


async def register_dynamic_question(
    matcher,
    question_text: str,
    question_index: int,
) -> None:
    """
    Register a dynamically inserted question with the matcher.

    This is used when branching rules add follow-up questions during the
    interview. If the matcher knows about these questions, Smart Skip can
    continue working correctly for them as well.

    Parameters
    ----------
    matcher : Any
        Matcher instance returned by initialize_chat_matcher(...).

    question_text : str
        Dynamic question text to register.

    question_index : int
        Dynamic question index assigned by the branching engine/runtime.

    Returns
    -------
    None

    Behavior
    --------
    - If matcher is None, this is a no-op.
    - If matcher does not implement add_dynamic_question(...), this is a no-op.
    - If question_text is empty, this is a no-op.
    """
    if matcher is None:
        logger.debug("[ChatMatcher] No matcher available for dynamic question registration")
        return

    if not question_text or not question_text.strip():
        logger.debug("[ChatMatcher] Empty dynamic question text; skipping registration")
        return

    if not hasattr(matcher, "add_dynamic_question"):
        logger.debug(
            "[ChatMatcher] Matcher does not support add_dynamic_question; skipping registration"
        )
        return

    try:
        result = matcher.add_dynamic_question(question_text.strip(), question_index)

        # Support both async and sync matcher implementations
        if hasattr(result, "__await__"):
            await result

        logger.info(
            f"[ChatMatcher] Registered dynamic question Q{question_index}: {question_text[:80]}"
        )

    except Exception as exc:
        logger.warning(
            f"[ChatMatcher] Failed to register dynamic question Q{question_index}: {exc}"
        )
