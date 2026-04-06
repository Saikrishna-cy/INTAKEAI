from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class SmartSkipFusionResult:
    accepted: set[int] = field(default_factory=set)
    llm_only_rejected: set[int] = field(default_factory=set)
    effective_threshold: float = 0.45
    signal_strength: float = 0.0


def _normalized_tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9/]+", (text or "").lower())


def estimate_signal_strength(text: str) -> float:
    tokens = _normalized_tokens(text)
    if not tokens:
        return 0.0

    word_count = len(tokens)
    long_enough = min(1.0, word_count / 16)
    unique_ratio = len(set(tokens)) / max(1, word_count)

    sentiment_or_reason_terms = (
        "because", "since", "but", "except", "issue", "problem", "helpful",
        "useful", "love", "hate", "like", "dislike", "recommend", "feature",
        "improve", "difficult", "easy",
    )
    term_hits = sum(1 for term in sentiment_or_reason_terms if term in (text or "").lower())
    term_score = min(1.0, term_hits / 3)

    raw = long_enough * 0.5 + unique_ratio * 0.2 + term_score * 0.3
    return round(max(0.0, min(1.0, raw)), 3)


def adaptive_smart_skip_threshold(base_threshold: float, user_text: str) -> float:
    tokens = _normalized_tokens(user_text)
    count = len(tokens)
    adjusted = base_threshold

    if count <= 4:
        adjusted += 0.07
    elif count >= 18:
        adjusted -= 0.03
    elif count >= 30:
        adjusted -= 0.05

    return max(0.35, min(0.60, round(adjusted, 3)))


def filter_embedding_skip_candidates(
    *,
    user_text: str,
    embedding_answered: set[int],
    question_lookup: dict[int, str],
) -> tuple[set[int], set[int]]:
    """
    Reject embedding-only SmartSkip candidates for open-ended questions unless the
    user's utterance contains cues that specifically match the question intent.

    This keeps rating-style skips permissive while preventing broad "I like these
    features" answers from falsely skipping content questions like "Which feature
    is the most useful, and why?".
    """
    user_norm = " ".join((user_text or "").strip().casefold().split())
    accepted: set[int] = set()
    rejected: set[int] = set()

    for q_idx in embedding_answered:
        q_text = " ".join((question_lookup.get(q_idx, "") or "").strip().casefold().split())
        if not q_text:
            accepted.add(q_idx)
            continue

        if (
            "most useful" in q_text
            or "most helpful" in q_text
            or "favorite feature" in q_text
            or ("which feature" in q_text and "why" in q_text)
        ):
            preference_markers = (
                "most useful", "most helpful", "favorite", "best", "stands out", "stand out",
            )
            if not any(marker in user_norm for marker in preference_markers):
                rejected.add(q_idx)
                continue

        if "encountered any difficulties" in q_text or "difficulties while using" in q_text:
            difficulty_markers = (
                "difficulty", "difficulties", "issue", "issues", "problem", "problems",
                "smooth", "no difficulties", "no issues", "no problems", "nothing",
                "none", "never",
            )
            if not any(marker in user_norm for marker in difficulty_markers):
                rejected.add(q_idx)
                continue

        if "additional features" in q_text or "improvements" in q_text or "future updates" in q_text:
            improvement_markers = (
                "improve", "improvement", "improvements", "would like", "i wish",
                "feature i'd like", "future", "add", "missing", "better if", "should have",
            )
            if not any(marker in user_norm for marker in improvement_markers):
                rejected.add(q_idx)
                continue

        accepted.add(q_idx)

    return accepted, rejected


def fuse_smart_skip_signals(
    *,
    user_text: str,
    rule_answered: set[int],
    llm_answered: set[int],
    embedding_answered: set[int],
    base_threshold: float,
) -> SmartSkipFusionResult:
    """
    Deterministic fusion:
    - deterministic rule matches are always accepted
    - embedding matches are accepted directly
    - llm-only matches are accepted only for sufficiently strong utterances
    - short/weak utterances require llm+embedding corroboration
    """
    signal_strength = estimate_signal_strength(user_text)
    tokens = _normalized_tokens(user_text)
    strong_llm = len(tokens) >= 8 and signal_strength >= 0.45

    accepted = set(rule_answered) | set(embedding_answered)
    llm_only = set(llm_answered) - set(embedding_answered) - set(rule_answered)

    if strong_llm:
        accepted.update(llm_only)

    return SmartSkipFusionResult(
        accepted=accepted | (set(llm_answered) & set(embedding_answered)),
        llm_only_rejected=llm_only - accepted,
        effective_threshold=adaptive_smart_skip_threshold(base_threshold, user_text),
        signal_strength=signal_strength,
    )
