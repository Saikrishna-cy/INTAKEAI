"""
SentimentEngine — Real-time sentiment analysis for interview utterances.

Runs asynchronously during the interview. Analyzes each participant utterance
and stores results in InterviewContext so the BranchingEngine and frontend
can react.

Uses OpenAI's API (same key already in use) for accurate multilingual
sentiment analysis. Falls back to a lightweight local heuristic if the API
is unavailable.
"""

from __future__ import annotations

import json
import logging
import os
import time

from convo_backend.analyze.engines.base import (
    BaseEngine,
    EngineResult,
    InterviewContext,
    SentimentLabel,
    SentimentResult,
)

logger = logging.getLogger("convo-engine-sentiment")

# Maps OpenAI response labels to our enum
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


class SentimentEngine(BaseEngine):
    """Analyzes sentiment of participant utterances in real-time."""

    def __init__(self):
        super().__init__("sentiment")
        self._client = None
        self._model = "gpt-4o-mini"
        self._language = "en"

    async def initialize(self, context: InterviewContext) -> None:
        """Initialize the OpenAI client for sentiment analysis."""
        try:
            import openai
            api_key = os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise ValueError("OPENAI_API_KEY not set")
            self._client = openai.AsyncOpenAI(api_key=api_key)
            self._model = os.getenv("SENTIMENT_MODEL", "gpt-4o-mini")
            self._language = context.participant_language
            self._initialized = True
            self.logger.info(f"[Sentiment] Initialized with model={self._model}, language={self._language}")
        except Exception as e:
            self.logger.warning(f"[Sentiment] OpenAI init failed, using local fallback: {e}")
            self._client = None
            self._initialized = True

    async def process_agent_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Agent speech doesn't need sentiment analysis — pass through."""
        return EngineResult(engine_name=self.name, success=True, data={"skipped": True})

    async def process_user_speech(self, text: str, context: InterviewContext) -> EngineResult:
        """Analyze sentiment of participant's speech."""
        if not text or len(text.strip()) < 10:
            return EngineResult(engine_name=self.name, success=True, data={"skipped": True, "reason": "too_short"})

        try:
            if self._client:
                result = await self._analyze_with_openai(text)
            else:
                result = self._analyze_local_fallback(text)

            # Store in context
            async with context._lock:
                context.sentiment_history.append(result)
                context.current_sentiment = result

                # Associate with current question
                q_idx = context.current_question_index
                if q_idx is not None:
                    result.question_index = q_idx
                    if q_idx not in context.question_sentiments:
                        context.question_sentiments[q_idx] = []
                    context.question_sentiments[q_idx].append(result)

                # Update rolling overall sentiment
                recent = context.sentiment_history[-10:]  # Last 10 utterances
                context.overall_sentiment_score = sum(s.score for s in recent) / len(recent)

            return EngineResult(
                engine_name=self.name,
                success=True,
                data={
                    "label": result.label.value,
                    "score": result.score,
                    "confidence": result.confidence,
                    "question_index": q_idx,
                },
            )

        except Exception as e:
            self.logger.warning(f"[Sentiment] OpenAI failed, falling back to local: {e}")
            try:
                result = self._analyze_local_fallback(text)
            except Exception as e2:
                self.logger.error(f"[Sentiment] Local fallback also failed: {e2}")
                return EngineResult(engine_name=self.name, success=False, error=str(e2))

            # Mirror the success path: store fallback result in context and return success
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
                context.overall_sentiment_score = sum(s.score for s in recent) / len(recent)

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

    async def _analyze_with_openai(self, text: str) -> SentimentResult:
        """Use OpenAI API for accurate sentiment analysis."""
        system_prompt = _SENTIMENT_SYSTEM_PROMPT.format(language=self._language)

        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": text},
            ],
            temperature=0.1,
            max_tokens=100,
            response_format={"type": "json_object"},
        )

        if not response.choices:
            raise ValueError("OpenAI returned empty choices (rate limit or content filter)")
        raw = response.choices[0].message.content
        if not raw:
            raise ValueError("OpenAI returned empty message content")
        parsed = json.loads(raw)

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

    def _analyze_local_fallback(self, text: str) -> SentimentResult:
        """Simple keyword-based fallback when OpenAI is unavailable."""
        text_lower = text.lower()

        positive_words = {"great", "love", "excellent", "amazing", "good", "happy", "enjoy", "fantastic", "wonderful", "easy", "helpful", "satisfied", "appreciate"}
        negative_words = {"bad", "hate", "terrible", "awful", "poor", "frustrating", "difficult", "annoying", "disappointed", "confusing", "worst", "angry", "useless"}

        pos_count = sum(1 for w in positive_words if w in text_lower)
        neg_count = sum(1 for w in negative_words if w in text_lower)
        total = pos_count + neg_count

        if total == 0:
            return SentimentResult(label=SentimentLabel.NEUTRAL, score=0.0, confidence=0.3, utterance_text=text[:200], speaker="participant", timestamp=time.time())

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

        return SentimentResult(label=label, score=score, confidence=0.4, utterance_text=text[:200], speaker="participant", timestamp=time.time())

    def get_question_summary(self, context: InterviewContext, question_index: int) -> dict:
        """Get sentiment summary for a specific question. Called by frontend API."""
        return context.get_question_sentiment_summary(question_index)

    def get_full_report(self, context: InterviewContext) -> dict:
        """Generate a full sentiment report for the interview. Called post-interview."""
        report = {
            "overall_score": context.overall_sentiment_score,
            "total_utterances_analyzed": len(context.sentiment_history),
            "per_question": {},
            "timeline": [],
        }

        for q_idx in sorted(context.question_sentiments.keys()):
            report["per_question"][q_idx] = context.get_question_sentiment_summary(q_idx)

        for s in context.sentiment_history:
            report["timeline"].append({
                "timestamp": s.timestamp,
                "label": s.label.value,
                "score": s.score,
                "confidence": s.confidence,
                "question_index": s.question_index,
                "text_preview": s.utterance_text[:80],
            })

        return report

    async def shutdown(self) -> None:
        """Clean up resources."""
        self._client = None
        self.logger.info("[Sentiment] Shutdown complete")
