"""
InterviewMemoryEngine — Real-time interview memory & context injection.

Tracks what the participant has said per question across the entire interview
and provides a live context summary that can be injected into the LLM's session
instructions so it never repeats itself and probes at the right depth.

Features
--------
- Per-question answer accumulation and provider-driven summarization
- Local TF-keyword summarization fallback (no extra dependencies)
- Answer completeness/depth scoring (0.0 shallow → 1.0 thorough)
- Key topic extraction per answer
- Context injection string — append to session instructions mid-interview
- Callback hook so agent.py can push updates to the runtime instructions

Why this file changed
---------------------
This engine previously created an OpenAI client directly and hardcoded model
selection in the engine itself.

That tightly coupled interview memory summarization to one vendor and made
provider migration harder.

This version:
- keeps the same engine behavior
- keeps extractive fallback
- moves provider/model resolution into the shared LLM layer
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter
from typing import Callable, Dict, List, Optional, Set

from convo_backend.analyze.engines.base import (
    BaseEngine,
    EngineResult,
    InterviewContext,
)
from convo_backend.llm.model_config import (
    get_memory_summarization_model,
    get_memory_summarization_temperature,
)
from convo_backend.llm.provider_registry import get_memory_text_provider

logger = logging.getLogger("convo-engine-memory")

# Cap utterances per question to prevent unbounded memory growth.
# At ~20 words/utterance × 50 = 1000 words max stored per question.
_MAX_UTTERANCES_PER_QUESTION = 50

# ---------------------------------------------------------------------------
# NLP helpers (zero external dependencies)
# ---------------------------------------------------------------------------

_STOP_WORDS: Set[str] = {
    "i", "me", "my", "myself", "we", "our", "ours", "ourselves", "you", "your",
    "yours", "he", "him", "his", "she", "her", "hers", "it", "its", "they",
    "them", "their", "what", "which", "who", "whom", "this", "that", "these",
    "those", "am", "is", "are", "was", "were", "be", "been", "being", "have",
    "has", "had", "do", "does", "did", "doing", "would", "should", "could",
    "might", "shall", "will", "can", "a", "an", "the", "and", "but", "if",
    "or", "because", "as", "until", "while", "of", "at", "by", "for", "with",
    "about", "into", "through", "during", "before", "after", "to", "from",
    "up", "in", "out", "on", "over", "again", "then", "when", "where", "how",
    "all", "each", "few", "more", "most", "other", "some", "no", "not", "only",
    "so", "than", "too", "very", "just", "now", "also", "really", "like",
    "know", "think", "yeah", "yes", "um", "uh", "okay", "well", "got", "thing",
    "things", "lot", "bit", "say", "said", "kind", "sort", "right", "actually",
}

_DEPTH_SIGNALS: List[str] = [
    "because", "the reason", "specifically", "in particular", "especially",
    "for example", "for instance", "such as", "notably", "primarily",
    "due to", "as a result", "therefore", "however", "although",
    "compared to", "rather than", "on the other hand", "what i mean is",
    "the main", "the biggest", "the most important",
]

_SHALLOW_SIGNALS: List[str] = [
    "i don't know", "not sure", "no idea", "nothing really", "i guess",
    "maybe", "probably", "not really", "not much", "not applicable",
    "i don't use it", "no comment", "pass", "i can't say",
]


def _tokenize(text: str) -> List[str]:
    return re.findall(r"\b[a-z]{3,}\b", text.lower())


def _extract_keywords(text: str, top_n: int = 6) -> List[str]:
    """Return top N non-stopword keywords from text by frequency."""
    tokens = [t for t in _tokenize(text) if t not in _STOP_WORDS]
    if not tokens:
        return []
    return [word for word, _ in Counter(tokens).most_common(top_n)]


def _score_completeness(text: str) -> float:
    """
    Score answer depth on 0.0 (silent/shallow) → 1.0 (thorough) scale.

    Weights
    -------
    45% word count       — more words generally = more content
    25% lexical richness — unique meaningful words relative to total
    30% depth signals    — presence of reasoning / example phrases
    -N  shallow penalty  — deflecting / don't-know phrases reduce the score
    """
    if not text or not text.strip():
        return 0.0

    text_lower = text.lower()
    words = text_lower.split()
    word_count = len(words)

    wc_score = min(1.0, word_count / 70)

    meaningful = [w for w in words if len(w) > 3 and w not in _STOP_WORDS]
    unique_ratio = len(set(meaningful)) / max(len(meaningful), 1)
    richness_score = min(1.0, unique_ratio * 1.4)

    depth_hits = sum(1 for phrase in _DEPTH_SIGNALS if phrase in text_lower)
    depth_score = min(1.0, depth_hits / 3)

    shallow_hits = sum(1 for phrase in _SHALLOW_SIGNALS if phrase in text_lower)
    penalty = min(0.5, shallow_hits * 0.18)

    raw = wc_score * 0.45 + richness_score * 0.25 + depth_score * 0.30
    return round(max(0.0, min(1.0, raw - penalty)), 3)


def _summarize_extractive(utterances: List[str], max_chars: int = 220) -> str:
    """
    Extractive summarization without any external library.
    Scores sentences by shared keyword density and returns the top 2–3.
    """
    full_text = " ".join(utterances)
    if len(full_text) <= max_chars:
        return full_text.strip()

    keywords = set(_extract_keywords(full_text, 12))
    sentences = [s.strip() for s in re.split(r"[.!?]+", full_text) if len(s.strip()) >= 8]

    scored = []
    for sent in sentences:
        tokens = set(_tokenize(sent))
        score = len(tokens & keywords)
        scored.append((score, sent))

    scored.sort(key=lambda x: x[0], reverse=True)

    result: List[str] = []
    chars = 0
    for _, sent in scored:
        if chars + len(sent) > max_chars:
            break
        result.append(sent)
        chars += len(sent)

    return ". ".join(result[:3]).strip() or full_text[:max_chars]


class InterviewMemoryEngine(BaseEngine):
    """
    Tracks per-question interview memory and provides context injection
    for the LLM so it generates targeted, non-repetitive follow-ups.

    Registers as engine "memory" in the InterviewOrchestrator. Must be
    registered AFTER SentimentEngine and BranchingEngine so that context
    fields written by them are available.
    """

    def __init__(self, use_llm_summarization: bool = True):
        super().__init__("memory")

        # Provider-driven summarization state
        self._provider = None
        self._use_llm = use_llm_summarization
        self._model = get_memory_summarization_model()
        self._temperature = get_memory_summarization_temperature()

        # Raw utterances accumulated per question index (1-indexed)
        self._question_utterances: Dict[int, List[str]] = {}

        # Optional callback invoked when memory changes
        self._context_update_callback: Optional[Callable] = None

        # Created inside initialize() because asyncio primitives should be created
        # while a running event loop exists.
        self._utterances_lock: Optional[asyncio.Lock] = None

    # ------------------------------------------------------------------
    # External API
    # ------------------------------------------------------------------

    def set_context_update_callback(self, callback: Callable) -> None:
        """
        Register an async callback invoked whenever interview memory changes.

        Expected signature
        ------------------
        async def callback(context_string: str) -> None
        """
        self._context_update_callback = callback

    # ------------------------------------------------------------------
    # BaseEngine interface
    # ------------------------------------------------------------------

    async def initialize(self, context: InterviewContext) -> None:
        """
        Initialize summarization provider when enabled.

        Behavior
        --------
        - Always initializes the utterance lock
        - Tries to resolve a shared LLM provider when LLM summarization is enabled
        - Falls back to local extractive summarization if provider init fails
        """
        self._utterances_lock = asyncio.Lock()

        if self._use_llm:
            try:
                self._provider = get_memory_text_provider()
                self.logger.info(
                    f"[Memory] LLM summarization enabled "
                    f"(provider={getattr(self._provider, 'provider_name', 'unknown')}, model={self._model})"
                )
            except Exception as exc:
                self._provider = None
                self.logger.warning(
                    f"[Memory] LLM summarization unavailable ({exc}) — using extractive summarization"
                )

        self._initialized = True
        self.logger.info("[Memory] Engine initialized")

    async def process_agent_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Agent speech does not generate memory — pass through."""
        return EngineResult(engine_name=self.name, success=True, data={"skipped": True})

    async def process_user_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """
        Accumulate the participant's utterance for the current question,
        score completeness, and extract key topics.
        """
        if not text or len(text.strip()) < 5:
            return EngineResult(
                engine_name=self.name,
                success=True,
                data={"skipped": True, "reason": "too_short"},
            )

        q_idx = context.current_question_index
        if q_idx is None:
            return EngineResult(
                engine_name=self.name,
                success=True,
                data={"skipped": True, "reason": "no_active_question"},
            )

        async with self._utterances_lock:
            bucket = self._question_utterances.setdefault(q_idx, [])

            if len(bucket) < _MAX_UTTERANCES_PER_QUESTION:
                bucket.append(text)
            else:
                bucket.pop(0)
                bucket.append(text)
                self.logger.debug(
                    f"[Memory] Q{q_idx} utterance buffer full ({_MAX_UTTERANCES_PER_QUESTION}); "
                    f"oldest entry replaced"
                )

            combined = " ".join(self._question_utterances[q_idx])

        completeness = _score_completeness(combined)
        keywords = _extract_keywords(combined, 6)

        async with context._lock:
            context.answer_completeness_scores[q_idx] = completeness
            context.covered_topics.update(keywords)

        return EngineResult(
            engine_name=self.name,
            success=True,
            data={
                "question_index": q_idx,
                "completeness_score": completeness,
                "keywords": keywords,
                "answer_word_count": len(combined.split()),
            },
        )

    async def shutdown(self) -> None:
        """Release provider reference and mark shutdown complete."""
        self._provider = None
        self.logger.info("[Memory] Shutdown complete")

    # ------------------------------------------------------------------
    # Summarization & context injection
    # ------------------------------------------------------------------

    async def finalize_question_summary(
        self,
        question_index: int,
        question_text: str,
        context: InterviewContext,
    ) -> str:
        """
        Generate and store a concise summary for a completed question.

        Call this when a question transition is detected.

        Returns
        -------
        str
            Final summary string, or empty string when no utterances exist.
        """
        async with self._utterances_lock:
            utterances = list(self._question_utterances.get(question_index, []))

        if not utterances:
            return ""

        if self._provider:
            summary = await self._summarize_with_llm(utterances, question_text.strip())
        else:
            summary = _summarize_extractive(utterances)

        async with context._lock:
            context.answer_summaries[question_index] = summary

        self.logger.info(
            f"[Memory] Q{question_index} summarized ({len(utterances)} utterances, "
            f"completeness={context.answer_completeness_scores.get(question_index, 0):.2f}): "
            f"{summary[:80]}…"
        )

        ctx_string = self.build_context_injection_string(context)
        if ctx_string and self._context_update_callback:
            try:
                await self._context_update_callback(ctx_string)
            except Exception as exc:
                self.logger.warning(f"[Memory] Context update callback failed: {exc}")

        return summary

    async def _summarize_with_llm(self, utterances: List[str], question: str) -> str:
        """
        Summarize one question's accumulated answer via the shared provider layer.

        Fallback behavior
        -----------------
        Any provider/model failure falls back to local extractive summarization.
        """
        full_answer = " ".join(utterances)
        if len(full_answer) > 900:
            full_answer = full_answer[:900] + "…"

        try:
            messages = [
                {
                    "role": "system",
                    "content": (
                        "You are summarizing a research interview answer. "
                        "Write 1–2 factual sentences capturing the participant's "
                        "key opinion, experience, or information. "
                        "Never infer or add details not in the answer. "
                        "Be concise."
                    ),
                },
                {
                    "role": "user",
                    "content": f"Question: {question}\nParticipant answer: {full_answer}",
                },
            ]

            content = await self._provider.generate_text(
                messages=messages,
                model=self._model,
                max_tokens=90,
                temperature=self._temperature,
            )

            if not content or not content.strip():
                self.logger.warning(
                    "[Memory] Provider returned empty summary content — using extractive fallback"
                )
                return _summarize_extractive(utterances)

            return content.strip()

        except Exception as exc:
            self.logger.warning(
                f"[Memory] LLM summarization failed ({exc}), using extractive fallback"
            )
            return _summarize_extractive(utterances)

    def build_context_injection_string(self, context: InterviewContext) -> str:
        """
        Build a compact memory block to append to the LLM's session instructions.

        Returns an empty string when there is no memory yet.
        """
        summaries: Dict[int, str] = getattr(context, "answer_summaries", {})
        completeness: Dict[int, float] = getattr(context, "answer_completeness_scores", {})
        topics: Set[str] = getattr(context, "covered_topics", set())
        questions: List[dict] = context.questions

        if not summaries:
            return ""

        lines = [
            "\n\n---",
            "## Live Interview Memory (auto-updated — use to avoid repetition)",
            "",
        ]

        for q_idx in sorted(summaries.keys()):
            summary = summaries[q_idx]
            depth = completeness.get(q_idx, 0.5)
            label = (
                "shallow" if depth < 0.35
                else "moderate" if depth < 0.65
                else "thorough"
            )

            q_text_preview = ""
            if q_idx <= len(questions):
                q_text_preview = questions[q_idx - 1].get("question", "")[:60]

            lines.append(f"**Q{q_idx}** [{label}]  _{q_text_preview}_")
            lines.append(f"  Participant said: {summary}")

            if depth < 0.35:
                lines.append(
                    "  → Answer was very brief. If on this topic: ask for a specific example or 'why'."
                )
            elif depth < 0.55:
                lines.append(
                    "  → Moderate depth. If revisiting: ask them to elaborate on one specific point."
                )

            lines.append("")

        if topics:
            top_topics = ", ".join(sorted(topics)[:12])
            lines.append(f"**Topics covered:** {top_topics}")

        lines.append("---\n")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Utilities for orchestrator / runtime integration
    # ------------------------------------------------------------------

    def get_completeness_score(self, question_index: int, context: InterviewContext) -> float:
        """Return answer completeness score (0–1) for a question."""
        return getattr(context, "answer_completeness_scores", {}).get(question_index, 0.0)

    def needs_deeper_probe(self, question_index: int, context: InterviewContext) -> bool:
        """Return True if the answer was shallow enough to warrant a follow-up probe."""
        return self.get_completeness_score(question_index, context) < 0.40

    def get_full_report(self, context: InterviewContext) -> dict:
        """Post-interview memory report for analytics."""
        summaries = getattr(context, "answer_summaries", {})
        completeness = getattr(context, "answer_completeness_scores", {})
        topics = getattr(context, "covered_topics", set())

        avg_depth = (
            sum(completeness.values()) / len(completeness) if completeness else 0.0
        )

        return {
            "questions_summarized": len(summaries),
            "avg_answer_depth": round(avg_depth, 3),
            "covered_topics": sorted(topics),
            "per_question": {
                q_idx: {
                    "summary": summaries[q_idx],
                    "completeness_score": round(completeness.get(q_idx, 0.0), 3),
                    "utterance_count": len(self._question_utterances.get(q_idx, [])),
                }
                for q_idx in sorted(summaries.keys())
            },
        }