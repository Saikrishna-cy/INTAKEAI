"""
SentimentEngine — Real-time sentiment analysis for interview utterances.

Runs asynchronously during the interview. Analyzes each participant utterance
and stores results in InterviewContext so the BranchingEngine and frontend
can react.

This version uses the shared provider layer for model-based sentiment analysis
and keeps a lightweight local heuristic fallback for degraded mode.

Why this file changed
---------------------
This engine previously created an OpenAI client directly and hardcoded model
selection inside the feature module.

That tightly coupled sentiment analysis to one vendor and made provider
migration harder.

This version:
- keeps the same runtime behavior
- keeps the local keyword fallback
- routes model/provider selection through the shared LLM layer
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from convo_backend.analyze.engines.base import (
    BaseEngine,
    EngineResult,
    InterviewContext,
    SentimentLabel,
    SentimentResult,
)
from convo_backend.llm.model_config import (
    get_sentiment_model,
    get_sentiment_temperature,
)
from convo_backend.llm.provider_registry import get_sentiment_text_provider

logger = logging.getLogger("convo-engine-sentiment")

# Maps provider response labels to our enum
_LABEL_MAP = {
    "very_positive": SentimentLabel.VERY_POSITIVE,
    "positive": SentimentLabel.POSITIVE,
    "neutral": SentimentLabel.NEUTRAL,
    "negative": SentimentLabel.NEGATIVE,
    "very_negative": SentimentLabel.VERY_NEGATIVE,
}

_SENTIMENT_SYSTEM_PROMPT = """You are a sentiment analysis engine for qualitative interview responses.
Analyze the participant's utterance and return ONLY a JSON object with these fields:
- "label": one of "very_positive", "positive", "neutral", "negative", "very_negative"
- "score": a float from -1.0 (very negative) to 1.0 (very positive)
- "confidence": a float from 0.0 to 1.0 indicating your confidence

Consider:
- The utterance is from a research interview, so context matters
- Detect subtle sentiment: frustration, enthusiasm, disappointment, satisfaction
- If the utterance is purely factual with no emotional content, label it "neutral"
- Consider cultural context for the language: {language}

Return ONLY the JSON object, no other text."""

_POSITIVE_HINTS = {
    "love", "great", "good", "helpful", "useful", "easy", "enjoy", "accurate",
    "smooth", "nice", "liked", "works well", "satisfied", "appreciate",
}
_NEGATIVE_HINTS = {
    "hate", "bad", "frustrating", "difficult", "confusing", "annoying", "issue",
    "problem", "slow", "wrong", "inaccurate", "missing", "hard", "awkward",
}
_HEDGES = {
    "maybe", "kind of", "sort of", "i guess", "a bit", "somewhat", "not sure",
    "okay", "fine", "alright",
}


class SentimentEngine(BaseEngine):
    """Analyzes sentiment of participant utterances in real-time."""

    def __init__(self):
        super().__init__("sentiment")
        self._provider = None
        self._model = get_sentiment_model()
        self._temperature = get_sentiment_temperature()
        self._language = "en"

    async def initialize(self, context: InterviewContext) -> None:
        """
        Initialize the sentiment provider.

        Behavior
        --------
        - resolve provider from shared registry
        - resolve model from centralized config
        - fall back to local heuristic mode if provider init fails
        """
        self._language = context.participant_language or "en"

        try:
            self._provider = get_sentiment_text_provider()
            self._initialized = True
            self.logger.info(
                f"[Sentiment] Initialized with provider="
                f"{getattr(self._provider, 'provider_name', 'unknown')}, "
                f"model={self._model}, language={self._language}"
            )
        except Exception as exc:
            self.logger.warning(
                f"[Sentiment] Provider init failed, using local fallback: {exc}"
            )
            self._provider = None
            self._initialized = True

    async def process_agent_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Agent speech does not need sentiment analysis."""
        return EngineResult(engine_name=self.name, success=True, data={"skipped": True})

    async def process_user_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """
        Analyze sentiment of participant speech.

        Strategy
        --------
        - use configured LLM provider when available
        - fall back to local heuristic mode on provider failure
        """
        if not text or len(text.strip()) < 10:
            return EngineResult(
                engine_name=self.name,
                success=True,
                data={"skipped": True, "reason": "too_short"},
            )

        try:
            if self._provider:
                result = await self._analyze_with_provider(text)
                used_fallback = False
            else:
                result = self._analyze_local_fallback(text)
                used_fallback = True

            result = self._normalize_sentiment_result(text, result)

            q_idx = await self._store_result_in_context(context, result)

            payload = {
                "label": result.label.value,
                "score": result.score,
                "confidence": result.confidence,
                "question_index": q_idx,
            }
            if used_fallback:
                payload["used_fallback"] = True

            return EngineResult(
                engine_name=self.name,
                success=True,
                data=payload,
            )

        except Exception as exc:
            self.logger.warning(
                f"[Sentiment] Provider analysis failed, falling back to local: {exc}"
            )

            try:
                result = self._analyze_local_fallback(text)
                result = self._normalize_sentiment_result(text, result)
                q_idx = await self._store_result_in_context(context, result)

                return EngineResult(
                    engine_name=self.name,
                    success=True,
                    data={
                        "label": result.label.value,
                        "score": result.score,
                        "confidence": result.confidence,
                        "question_index": q_idx,
                        "used_fallback": True,
                    },
                )

            except Exception as fallback_exc:
                self.logger.error(
                    f"[Sentiment] Local fallback also failed: {fallback_exc}"
                )
                return EngineResult(
                    engine_name=self.name,
                    success=False,
                    error=str(fallback_exc),
                )

    async def _store_result_in_context(
        self,
        context: InterviewContext,
        result: SentimentResult,
    ) -> int | None:
        """
        Store the sentiment result in InterviewContext and update rolling state.

        Returns
        -------
        int | None
            Current question index associated with the result.
        """
        async with context._lock:
            context.sentiment_history.append(result)
            context.current_sentiment = result

            q_idx = context.current_question_index
            if q_idx is not None:
                result.question_index = q_idx
                if q_idx not in context.question_sentiments:
                    context.question_sentiments[q_idx] = []
                context.question_sentiments[q_idx].append(result)

            recent = context.sentiment_history[-10:]
            context.overall_sentiment_score = (
                sum(s.score for s in recent) / len(recent)
                if recent
                else 0.0
            )

        return q_idx

    async def _analyze_with_provider(self, text: str) -> SentimentResult:
        """
        Use the shared text provider for sentiment analysis.

        The provider is instructed to return JSON only. We then parse and clamp
        the output into the engine's stable SentimentResult structure.
        """
        system_prompt = _SENTIMENT_SYSTEM_PROMPT.format(language=self._language)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ]

        raw = await self._provider.generate_text(
            messages=messages,
            model=self._model,
            max_tokens=100,
            temperature=self._temperature,
            response_format={"type": "json_object"},
        )

        if not raw or not raw.strip():
            raise ValueError("Provider returned empty sentiment response")

        parsed = self._parse_sentiment_json(raw)

        label = _LABEL_MAP.get(parsed.get("label", "neutral"), SentimentLabel.NEUTRAL)
        score = max(-1.0, min(1.0, float(parsed.get("score", 0.0))))
        confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.5))))

        return SentimentResult(
            label=label,
            score=score,
            confidence=confidence,
            utterance_text=text[:200],
            speaker="participant",
            timestamp=time.time(),
        )

    def _parse_sentiment_json(self, raw: str) -> dict[str, Any]:
        """
        Parse provider output into a JSON object.

        Supported recovery paths
        ------------------------
        1. Direct JSON object
        2. Fenced code block with optional json/JSON tag
        3. First balanced JSON object inside surrounding prose
        """
        cleaned = (raw or "").strip()
        if not cleaned:
            raise ValueError("Provider returned empty sentiment response")

        # Path 1: direct parse
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

        # Path 2: fenced JSON block, case-insensitive language tag
        fenced_match = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if fenced_match:
            candidate = fenced_match.group(1).strip()
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed

        # Path 3: extract first balanced JSON object from mixed prose
        candidate = self._extract_first_json_object(cleaned)
        if candidate:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed

        raise ValueError("Provider returned unparsable sentiment JSON")

    def _extract_first_json_object(self, text: str) -> str | None:
        """
        Extract the first balanced {...} object from arbitrary text.
        """
        start = text.find("{")
        if start == -1:
            return None

        depth = 0
        in_string = False
        escape = False

        for idx in range(start, len(text)):
            ch = text[idx]

            if in_string:
                if escape:
                    escape = False
                elif ch == "\\":
                    escape = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
                continue

            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]

        return None

    def _analyze_local_fallback(self, text: str) -> SentimentResult:
        """
        Simple keyword-based fallback when model-based sentiment is unavailable.
        """
        text_lower = text.lower()

        positive_words = {
            "great", "love", "excellent", "amazing", "good", "happy", "enjoy",
            "fantastic", "wonderful", "easy", "helpful", "satisfied", "appreciate",
        }
        negative_words = {
            "bad", "hate", "terrible", "awful", "poor", "frustrating", "difficult",
            "annoying", "disappointed", "confusing", "worst", "angry", "useless",
        }

        pos_count = sum(1 for w in positive_words if w in text_lower)
        neg_count = sum(1 for w in negative_words if w in text_lower)
        total = pos_count + neg_count

        if total == 0:
            return SentimentResult(
                label=SentimentLabel.NEUTRAL,
                score=0.0,
                confidence=0.3,
                utterance_text=text[:200],
                speaker="participant",
                timestamp=time.time(),
            )

        score = (pos_count - neg_count) / max(total, 1)
        score = max(-1.0, min(1.0, score))

        if score > 0.5:
            label = SentimentLabel.VERY_POSITIVE
        elif score > 0.1:
            label = SentimentLabel.POSITIVE
        elif score < -0.5:
            label = SentimentLabel.VERY_NEGATIVE
        elif score < -0.1:
            label = SentimentLabel.NEGATIVE
        else:
            label = SentimentLabel.NEUTRAL

        return SentimentResult(
            label=label,
            score=score,
            confidence=0.4,
            utterance_text=text[:200],
            speaker="participant",
            timestamp=time.time(),
        )

    def _normalize_sentiment_result(self, text: str, result: SentimentResult) -> SentimentResult:
        """
        Dampen overconfident sentiment on weak inputs and align extreme scores to
        the actual lexical signal present in the utterance.
        """
        text_lower = (text or "").lower()
        tokens = re.findall(r"\b[\w/']+\b", text_lower)
        word_count = len(tokens)

        pos_hits = sum(1 for hint in _POSITIVE_HINTS if hint in text_lower)
        neg_hits = sum(1 for hint in _NEGATIVE_HINTS if hint in text_lower)
        hedge_hits = sum(1 for hint in _HEDGES if hint in text_lower)
        cue_strength = pos_hits + neg_hits

        length_factor = min(1.0, word_count / 18) if word_count > 0 else 0.0
        lexical_factor = min(1.0, cue_strength / 2) if cue_strength > 0 else 0.0
        signal_strength = max(length_factor * 0.6 + lexical_factor * 0.4, 0.15 if word_count else 0.0)

        adjusted_score = result.score
        if cue_strength == 0:
            # Purely factual answers should not retain strong model sentiment.
            adjusted_score *= 0.2
        elif word_count < 8:
            adjusted_score *= 0.65

        if hedge_hits:
            adjusted_score *= max(0.45, 1.0 - 0.18 * hedge_hits)

        if pos_hits and neg_hits:
            adjusted_score *= 0.6

        adjusted_confidence = min(result.confidence, 0.55 + signal_strength * 0.35)
        if word_count < 8:
            adjusted_confidence = min(adjusted_confidence, 0.72)
        if cue_strength == 0:
            if abs(adjusted_score) > 0.15:
                adjusted_confidence = min(adjusted_confidence, 0.45)
            else:
                adjusted_confidence = min(adjusted_confidence, 0.5)

        adjusted_score = max(-1.0, min(1.0, round(adjusted_score, 3)))
        adjusted_confidence = max(0.2, min(0.98, round(adjusted_confidence, 3)))

        if adjusted_score > 0.7:
            label = SentimentLabel.VERY_POSITIVE
        elif adjusted_score > 0.2:
            label = SentimentLabel.POSITIVE
        elif adjusted_score < -0.7:
            label = SentimentLabel.VERY_NEGATIVE
        elif adjusted_score < -0.2:
            label = SentimentLabel.NEGATIVE
        else:
            label = SentimentLabel.NEUTRAL

        return SentimentResult(
            label=label,
            score=adjusted_score,
            confidence=adjusted_confidence,
            utterance_text=result.utterance_text,
            speaker=result.speaker,
            timestamp=result.timestamp,
            question_index=result.question_index,
        )

    def get_question_summary(self, context: InterviewContext, question_index: int) -> dict:
        """Get sentiment summary for a specific question."""
        return context.get_question_sentiment_summary(question_index)

    def get_full_report(self, context: InterviewContext) -> dict:
        """Generate a full sentiment report for the interview."""
        report = {
            "overall_score": context.overall_sentiment_score,
            "total_utterances_analyzed": len(context.sentiment_history),
            "per_question": {},
            "timeline": [],
        }

        for q_idx in sorted(context.question_sentiments.keys()):
            report["per_question"][q_idx] = context.get_question_sentiment_summary(q_idx)

        for sentiment in context.sentiment_history:
            report["timeline"].append({
                "timestamp": sentiment.timestamp,
                "label": sentiment.label.value,
                "score": sentiment.score,
                "confidence": sentiment.confidence,
                "question_index": sentiment.question_index,
                "text_preview": sentiment.utterance_text[:80],
            })

        return report

    async def shutdown(self) -> None:
        """Clean up provider references."""
        self._provider = None
        self.logger.info("[Sentiment] Shutdown complete")
