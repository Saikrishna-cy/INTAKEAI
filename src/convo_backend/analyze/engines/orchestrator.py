"""
InterviewOrchestrator — Central coordinator for all analysis engines.

The orchestrator is the single integration point between the existing
agent.py and the modular engine system. It:

1. Manages engine lifecycle (init, process, shutdown)
2. Routes speech events to all registered engines in registered order
3. Provides a clean API for agent.py to call
4. Sends engine results to the frontend via LiveKit data channel

agent.py only needed ~20 lines of changes to integrate the entire engine system.
"""

# =============================================================================
# 🧪 How to Test — Modular Engine Integration (Sentiment + Branching)
# =============================================================================
#
# 🎯 Objective
# Verify that SentimentEngine and BranchingEngine activate correctly during
# a live interview and that their results reach the frontend in real-time via
# the LiveKit data channel.
#
# Since both engines share a single InterviewContext object and run in the same
# async pipeline, we are testing END-TO-END data flow — not individual functions.
#
# ✅ What We Are Verifying
#   - SentimentEngine scores every participant utterance (score -1.0 to +1.0)
#   - BranchingEngine reads that score and fires rules when thresholds are crossed
#   - Triggered rules correctly skip / insert questions in InterviewContext
#   - Engine results are emitted to the frontend as LiveKit data channel events
#   - Question exclusion in the matcher now includes branch-skipped questions
#   - Smart Skip detection runs in parallel without blocking the speech pipeline
#
# 🧠 Architecture (so your teammate knows what calls what)
#
#   agent.py
#     └─ on_user_speech_committed(msg)
#           ├─ Task 1: orchestrator.on_user_speech(text)
#           │     ├─ SentimentEngine.process_user_speech()  ← scores tone
#           │     └─ BranchingEngine.process_user_speech()  ← evaluates rules
#           │           └─ _apply_rule() → modifies InterviewContext.question_order
#           └─ Task 2: matcher.detect_answered_questions()  ← Smart Skip
#
#   orchestrator._emit_engine_event()
#     └─ tracker.send_tracking_event()  ← LiveKit data channel → frontend
#
# 🧪 Step-by-Step Testing Plan
#
# 🧪 Phase 1 — Local Unit Smoke Test
#   Step 1: Run the engines directly with a mock InterviewContext:
#
#       from convo_backend.analyze.engines import (
#           InterviewOrchestrator, InterviewContext, SentimentEngine, BranchingEngine
#       )
#       import asyncio
#
#       async def test():
#           ctx = InterviewContext(
#               study_id="test-001", study_language="en", participant_language="en",
#               participant_id="p-001",
#               questions=[
#                   {"question": "How did you feel about the product?",
#                    "branching_rules": [{"rule_id": "neg_skip", "conditions": [
#                        {"type": "sentiment_below", "threshold": -0.2}
#                    ], "skip_questions": [3]}]},
#                   {"question": "What did you like most?"},
#                   {"question": "Would you recommend it?"},
#               ],
#               total_questions=3,
#           )
#           orch = InterviewOrchestrator()
#           orch.register_engine(SentimentEngine())
#           orch.register_engine(BranchingEngine())
#           await orch.initialize(ctx)
#
#           # Simulate a negative participant response
#           results = await orch.on_user_speech("I was disappointed and quite frustrated.")
#           print("Engine results:", [r.data for r in results])
#           print("Questions to skip:", orch.get_questions_to_skip())
#           # Expected: question 3 is in get_questions_to_skip()
#
#       asyncio.run(test())
#
# 🧪 Phase 2 — Live Interview Integration Test
#   Step 1: Start a real interview session with a study that has branching_rules
#           defined in the studies_questions table (run migration.sql first).
#   Step 2: Speak a clearly negative response (e.g., "I really hated it").
#   Step 3: Check agent logs for these lines:
#               [Engines] sentiment: {'label': 'NEGATIVE', 'score': ..., 'confidence': ...}
#               [Engines] branching: {'rules_triggered': [...], 'question_order': [...]}
#   Step 4: Confirm the next question the agent asks skipped the branched-out question.
#
# 🧪 Phase 3 — Frontend Data Channel Verification
#   Step 1: Open the browser DevTools → Network → WS (LiveKit websocket).
#   Step 2: Complete step 2 from Phase 2 above.
#   Step 3: Look for data channel messages with topic "question_tracking".
#           The payload should include:
#               { "type": "engine_sentiment_update", "engine": "sentiment", "data": {...} }
#               { "type": "engine_branching_update", "engine": "branching", "data": {...} }
#
# 🔍 Phase 4 — Runtime Log Verification (Extra Safety)
#   To confirm both engines are actually running, add a temporary log line:
#
#       # In SentimentEngine.process_user_speech():
#       logger.info("SENTIMENT_ENGINE_CALLED")
#
#       # In BranchingEngine.process_user_speech():
#       logger.info("BRANCHING_ENGINE_CALLED")
#
#   Run a live interview. Both lines must appear in sequence.
#   If BRANCHING_ENGINE_CALLED appears without SENTIMENT_ENGINE_CALLED it means
#   engine registration order is wrong (sentiment must be registered first).
#
# 🔥 What We Are NOT Testing
#   - UI chart rendering or sentiment visualisations
#   - Frontend state management
#   - The semantic matcher (tested separately in test_semantic_matcher.py)
#   - Translation logic
#   - Egress / recording behaviour
#
# ✅ Definition of Done
#   Integration is confirmed when ALL of the following are true:
#   ☑ Sentiment scores appear in agent logs per utterance
#   ☑ Branching rules fire when conditions are met (check logs)
#   ☑ Skipped questions do NOT get re-asked by the agent
#   ☑ Dynamic follow-up questions (from add_questions rules) appear in question_order
#   ☑ Frontend receives engine_sentiment_update events on the data channel
#   ☑ Cleanup logs show "[Cleanup] Shutting down analysis engines" without errors
#   ☑ No unhandled exceptions in background engine tasks during a full session
#
# 🧠 Summary — Before vs After This Change
#
#   BEFORE:
#     - Agent only tracked which question number was being asked
#     - No real-time tone awareness
#     - Question flow was always sequential (no branching)
#     - Smart Skip only excluded manually-skipped questions
#
#   AFTER:
#     - SentimentEngine scores every participant response in real-time
#     - BranchingEngine can skip, insert, or reorder questions dynamically
#     - Smart Skip exclusion now also includes branch-skipped questions
#     - Engine results stream to the frontend via the existing data channel
#     - All engines shut down cleanly on session end
#
# =============================================================================

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Dict, List, Optional

from convo_backend.analyze.engines.base import (
    BaseEngine,
    EngineResult,
    InterviewContext,
)

logger = logging.getLogger("convo-orchestrator")


class InterviewOrchestrator:
    """
    Central coordinator for modular analysis engines.

    Usage in agent.py:
        orchestrator = InterviewOrchestrator()
        orchestrator.register_engine(SentimentEngine())
        orchestrator.register_engine(BranchingEngine())
        await orchestrator.initialize(context)

        # In speech handlers:
        results = await orchestrator.on_agent_speech(text)
        results = await orchestrator.on_user_speech(text)

        # Cleanup:
        await orchestrator.shutdown()
    """

    def __init__(self):
        self._engines: Dict[str, BaseEngine] = {}
        self._engine_order: List[str] = []  # Execution order matters
        self._context: Optional[InterviewContext] = None
        self._initialized = False
        self._data_channel_callback = None  # Set by agent.py for LiveKit events

    def register_engine(self, engine: BaseEngine) -> None:
        """Register an analysis engine. Order of registration = execution order."""
        self._engines[engine.name] = engine
        self._engine_order.append(engine.name)
        logger.info(f"[Orchestrator] Registered engine: {engine.name}")

    def set_data_channel_callback(self, callback) -> None:
        """Set callback for sending events to frontend via LiveKit data channel."""
        self._data_channel_callback = callback

    async def initialize(self, context: InterviewContext) -> None:
        """Initialize all registered engines with the interview context."""
        self._context = context
        errors = []

        for name in self._engine_order:
            engine = self._engines[name]
            try:
                await engine.initialize(context)
                logger.info(f"[Orchestrator] Engine '{name}' initialized")
            except Exception as e:
                logger.error(f"[Orchestrator] Engine '{name}' init failed: {e}")
                errors.append((name, str(e)))

        critical_failed = [name for name, _ in errors if name in {"sentiment", "branching"}]
        if critical_failed:
            logger.error(
                f"[Orchestrator] Critical engine(s) failed to initialize: {critical_failed} "
                f"— orchestrator will NOT be marked initialized"
            )
            raise RuntimeError(f"Critical engine initialization failed: {critical_failed}")

        self._initialized = True
        if errors:
            logger.warning(f"[Orchestrator] Non-critical engine(s) failed to initialize: {errors}")

    async def on_agent_speech(self, text: str) -> List[EngineResult]:
        """Route agent speech to all engines. Returns list of results."""
        if not self._initialized or not self._context:
            return []

        self._context.last_agent_speech = text
        results = []

        for name in self._engine_order:
            engine = self._engines.get(name)
            if engine is None:
                logger.warning(f"[Orchestrator] Engine '{name}' in order list but not registered — skipping")
                continue
            result = await engine.safe_process(engine.process_agent_speech, text, self._context)
            results.append(result)

        return results

    async def on_user_speech(self, text: str) -> List[EngineResult]:
        """
        Route user speech to all engines in order.

        IMPORTANT: SentimentEngine must run BEFORE BranchingEngine so that
        branching conditions can access the latest sentiment score.
        """
        if not self._initialized or not self._context:
            return []

        self._context.last_user_speech = text
        self._context.last_activity_time = time.time()

        # Add to utterance history
        self._context.utterances.append({
            "speaker": "participant",
            "text": text,
            "timestamp": time.time(),
        })

        results = []
        for name in self._engine_order:
            engine = self._engines.get(name)
            if engine is None:
                logger.warning(f"[Orchestrator] Engine '{name}' in order list but not registered — skipping")
                continue
            result = await engine.safe_process(engine.process_user_speech, text, self._context)
            results.append(result)

            # After each engine, check if we need to send events
            if result.success and not result.data.get("skipped"):
                await self._emit_engine_event(name, result)

        return results

    async def _emit_engine_event(self, engine_name: str, result: EngineResult) -> None:
        """Send engine result to frontend via data channel callback.

        Fix #15: Sanitize result.data before broadcasting — drop any string values
        longer than 100 chars so raw utterance text or error messages containing
        participant speech are never sent over the data channel.
        """
        if not self._data_channel_callback:
            return

        try:
            # Sanitize: exclude long string values that could contain PII / raw speech
            safe_data = {
                k: v for k, v in result.data.items()
                if not isinstance(v, str) or len(v) <= 100
            }

            event = {
                "type": f"engine_{engine_name}_update",
                "engine": engine_name,
                "data": safe_data,
                "timestamp": time.time(),
                "processing_time_ms": result.processing_time_ms,
            }
            await self._data_channel_callback(event)
        except Exception as e:
            logger.warning(f"[Orchestrator] Failed to emit event for {engine_name}: {e}")

    def get_context(self) -> Optional[InterviewContext]:
        """Get the current interview context."""
        return self._context

    def get_engine(self, name: str) -> Optional[BaseEngine]:
        """Return a registered engine by name, or None if not found."""
        return self._engines.get(name)

    def get_questions_to_skip(self) -> set:
        """Get all questions that should be skipped (by branching rules)."""
        if not self._context:
            return set()
        return self._context.questions_skipped_by_branch.copy()

    def get_dynamic_questions(self) -> List[dict]:
        """Get dynamic questions inserted by branching rules."""
        if not self._context:
            return []
        return self._context.dynamic_questions[:]

    def get_next_question(self) -> Optional[int]:
        """Get the next question index to ask, respecting branching."""
        if not self._context:
            return None
        return self._context.get_next_question_index()

    def get_sentiment_report(self) -> dict:
        """Get the full sentiment analysis report for the interview."""
        if not self._context:
            return {}
        sentiment_engine = self._engines.get("sentiment")
        if sentiment_engine and hasattr(sentiment_engine, "get_full_report"):
            return sentiment_engine.get_full_report(self._context)
        return {}

    async def shutdown(self) -> None:
        """Shut down all engines in reverse order."""
        for name in reversed(self._engine_order):
            engine = self._engines[name]
            try:
                await engine.shutdown()
                logger.info(f"[Orchestrator] Engine '{name}' shut down")
            except Exception as e:
                logger.warning(f"[Orchestrator] Engine '{name}' shutdown error: {e}")

        self._initialized = False
        logger.info("[Orchestrator] All engines shut down")
