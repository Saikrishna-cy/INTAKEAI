from __future__ import annotations
import time
import os
import logging
import asyncio
import json
import signal
from dotenv import load_dotenv
from datetime import datetime
from livekit import api
from livekit import rtc 
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    llm,
)
try:
    from livekit.agents.utils.aio.channel import ChanClosed
except ImportError:
    # Fallback if ChanClosed is not available in this version
    ChanClosed = Exception
from livekit.agents.multimodal import MultimodalAgent
from livekit.plugins import openai

from livekit.agents.worker import WorkerPermissions

from supabase import create_client

from convo_backend.storage.supabase.supabase_client import fetch_study_and_questions
from convo_backend.storage.supabase.supabase_async import (
    fetch_study_and_questions_async,
    fetch_study_and_questions_with_translations_async,
)
from convo_backend.agent_runtime.agent.prompts import create_interview_guide
from convo_backend.collect.translation.question_translator import get_translator
# NOTE: Do not import heavy matchers at module import time to reduce parent process memory.
from convo_backend.agent_runtime.security.security_utils import validate_participant_id, anonymize_participant_id, sanitize_for_logging
from convo_backend.storage.caching.embeddings_cache import get_or_create_question_embeddings

# NEW: Modular engine imports — real-time sentiment analysis + conditional question branching.
# SentimentEngine analyses participant tone per utterance.
# BranchingEngine reads that sentiment and modifies the question order accordingly.
# InterviewOrchestrator wires them together and routes speech events from agent.py.
from convo_backend.analyze.engines import (
    InterviewOrchestrator,
    InterviewContext,
    SentimentEngine,
    BranchingEngine,
    InterviewMemoryEngine,
)

from typing import Annotated, Optional

load_dotenv(dotenv_path=".env.local")
logger = logging.getLogger("convo-agent-worker")
logger.setLevel(logging.INFO)

# --- Module-level cleanup delegate ---
# cleanup_agent_and_connections is defined as a nested closure inside run_multimodal_agent
# (because it captures nonlocal session state). This module-level delegate makes it
# importable and patchable by tests, while delegating to the active session's closure.
from typing import Optional, Callable
_active_cleanup_fn: Optional[Callable] = None

async def cleanup_agent_and_connections() -> None:
    """Module-level entrypoint — delegates to the active session's cleanup closure."""
    if _active_cleanup_fn is not None:
        await _active_cleanup_fn()

# --- Lightweight model warmup (non-blocking for event loop) ---
_warmup_done = False
_warmup_lock = asyncio.Lock()

async def warmup_models() -> None:
    """Preload heavy ML models once per process without blocking the event loop.

    Uses a background thread to load sentence-transformer weights into the
    in-process cache so first job latency is minimized.
    """
    global _warmup_done
    if _warmup_done:
        return
    async with _warmup_lock:
        if _warmup_done:
            return
        def _preload_sync():
            try:
                # Check if we're using OpenAI or local embeddings
                import os
                if os.getenv("EMBEDDING_PROVIDER", "local") in ["openai", "hybrid"]:
                    logger.info("Using OpenAI embeddings - no preload needed")
                else:
                    # Lazy import to avoid heavy work at module import time
                    from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model
                    preload_model()
                    logger.info("Successfully preloaded enhanced semantic matcher model")
            except Exception as e:
                logger.warning(f"Warmup preload skipped/non-fatal: {e}")
        # Run model load off the event loop
        await asyncio.to_thread(_preload_sync)
        _warmup_done = True


class QuestionTracker:
    """Tracks question progress and sends real-time updates via data channel"""
    
    def __init__(self, ctx: JobContext, participant_id: str, total_questions: int):
        self.ctx = ctx
        # Validate and anonymize participant ID for security
        try:
            self.participant_id = validate_participant_id(participant_id)
            self.anonymous_id = anonymize_participant_id(participant_id)
        except ValueError as e:
            logger.error(f"Invalid participant ID: {e}")
            raise
        self.total_questions = total_questions
        self.current_question = 0
        self.question_states = {}  # Track state of each question
        self.last_event_time = time.time()
        self._state_lock = asyncio.Lock()  # Prevent race conditions in state updates
        self._questions_asked_ids = set()  # Track which questions have been asked (1-indexed)

    def get_unanswered_question_indices(self) -> set:
        """Return set of question indices not yet asked (1-indexed)."""
        return set(range(1, self.total_questions + 1)) - self._questions_asked_ids

    def get_remaining_count(self) -> int:
        """Return number of questions not yet asked."""
        return self.total_questions - len(self._questions_asked_ids)

    def get_progress_summary(self) -> dict:
        """Return progress summary for logging and prompt injection."""
        return {
            "total": self.total_questions,
            "asked": len(self._questions_asked_ids),
            "remaining": self.get_remaining_count(),
            "asked_indices": sorted(self._questions_asked_ids),
            "unanswered_indices": sorted(self.get_unanswered_question_indices()),
        }

    async def mark_question_started(self, question_num: int):
        """Send event when a question starts"""
        async with self._state_lock:
            self.current_question = question_num
            self.question_states[question_num] = "in_progress"
            self._questions_asked_ids.add(question_num)  # Track for exclusion filter

        await self.send_tracking_event({
            "type": "question_started",
            "questionNumber": question_num,
            "participantId": self.anonymous_id,  # Use anonymized ID for privacy
            "timestamp": datetime.now().isoformat(),
            "totalQuestions": self.total_questions,
            "remaining": self.get_remaining_count(),  # Include progress for frontend display
        })
        progress = self.get_progress_summary()
        logger.info(
            f"[QuestionTracker] Question {question_num} started | "
            f"Progress: {progress['asked']}/{progress['total']} | "
            f"Remaining: {progress['unanswered_indices']}"
        )
        
    async def mark_question_completed(self, question_num: int):
        """Send event when a question is completed"""
        async with self._state_lock:
            self.question_states[question_num] = "completed"
        
        await self.send_tracking_event({
            "type": "question_completed",
            "questionNumber": question_num,
            "participantId": self.anonymous_id,  # Use anonymized ID for privacy
            "timestamp": datetime.now().isoformat(),
            "totalQuestions": self.total_questions
        })
        logger.info(f"[QuestionTracker] Question {question_num} completed")
        
    async def send_tracking_event(self, data: dict, retry_count: int = 0, max_retries: int = 3):
        """Send tracking event via data channel with retry logic"""
        try:
            # Add metadata
            data["source"] = "backend_agent"
            data["sessionTime"] = time.time() - self.last_event_time
            
            # Convert to JSON and send via data channel
            payload = json.dumps(data).encode('utf-8')
            
            # Decide reliability: critical events reliable, low-importance events unreliable
            evt_type = data.get("type", "")
            is_critical = evt_type not in ("heartbeat", "state_sync")
            
            # Publish to all participants with a short timeout to avoid event loop stalls
            publish_coro = self.ctx.room.local_participant.publish_data(
                payload=payload,
                reliable=is_critical,
                topic="question_tracking"
            )
            await asyncio.wait_for(publish_coro, timeout=1.0)
            
            logger.info(f"[QuestionTracker] Sent event: {data['type']} for question {data.get('questionNumber', 'N/A')}")
            self.last_event_time = time.time()
            
        except Exception as e:
            logger.error(f"[QuestionTracker] Failed to send tracking event (attempt {retry_count + 1}/{max_retries}): {e}")
            
            # Implement exponential backoff retry
            if retry_count < max_retries:
                wait_time = 2 ** retry_count  # 1s, 2s, 4s
                logger.info(f"[QuestionTracker] Retrying in {wait_time} seconds...")
                await asyncio.sleep(wait_time)
                await self.send_tracking_event(data, retry_count + 1, max_retries)
            else:
                logger.critical(f"[QuestionTracker] Failed to send event after {max_retries} attempts. Event lost: {data['type']}")
            
    async def send_heartbeat(self):
        """Send periodic heartbeat to confirm connection"""
        # Fix #1: use anonymous_id — raw participant_id was leaking over data channel
        await self.send_tracking_event({
            "type": "heartbeat",
            "participantId": self.anonymous_id,
            "timestamp": datetime.now().isoformat(),
            "questionStates": self.question_states
        })

    async def sync_state(self):
        """Send current state for synchronization"""
        # Fix #1: use anonymous_id — raw participant_id was leaking over data channel
        await self.send_tracking_event({
            "type": "state_sync",
            "participantId": self.anonymous_id,
            "timestamp": datetime.now().isoformat(),
            "currentQuestion": self.current_question,
            "questionStates": self.question_states,
            "totalQuestions": self.total_questions
        })


# Note: The monitor_question_transitions function has been removed
# Question tracking is now handled directly via MultimodalAgent event handlers
# See the on_agent_speech_committed handler in the entrypoint function

async def entrypoint(ctx: JobContext):
    logger.info(f"connecting to room {ctx.room.name}")
    # Ensure heavy models are preloaded without blocking LiveKit's event loop
    await warmup_models()
    await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)
    
    # Track if we need to cleanup at the entrypoint level
    entrypoint_cleanup_done = False

    async with api.LiveKitAPI(
            os.environ["LIVEKIT_URL"],
            os.environ["LIVEKIT_API_KEY"],
            os.environ["LIVEKIT_API_SECRET"],
    ) as lkapi:
        file_name = f"{ctx.room.name}"
        
        # Wait for participant to join BEFORE starting egress to keep join path responsive
        participant = await ctx.wait_for_participant()

        # Egress configuration (ensure video recording as required)
        EGRESS_ENABLED = os.getenv("EGRESS_ENABLED", "true").lower() == "true"
        REQUIRE_EGRESS_BEFORE_SPEAK = os.getenv("REQUIRE_EGRESS_BEFORE_SPEAK", "true").lower() == "true"
        egress_start_time = None
        if EGRESS_ENABLED:
            # Default to video recording (audio_only = False)
            audio_only = os.getenv("EGRESS_AUDIO_ONLY", "false").lower() == "true"
            # Default preset lowered to 540p for faster startup (still 30fps)
            preset_name = os.getenv("EGRESS_PRESET", "H264_540P_30")

            # Resolve preset robustly across SDK versions
            def _resolve_preset(name: str):
                try:
                    return getattr(api.EncodingOptionsPreset, name)
                except Exception:
                    # Fallbacks by priority
                    for candidate in [
                        "H264_540P_30",
                        "H264_720P_30",
                        "H264_480P_30",
                        "H264_360P_30",
                    ]:
                        if hasattr(api.EncodingOptionsPreset, candidate):
                            return getattr(api.EncodingOptionsPreset, candidate)
                    # As a last resort, raise to surface clear error
                    raise AttributeError(f"Unsupported EGRESS_PRESET '{name}' and no known fallback present in this SDK")

            preset = _resolve_preset(preset_name)

            egress_req = api.RoomCompositeEgressRequest(
                room_name=ctx.room.name,
                audio_only=audio_only,
                layout=None if audio_only else "speaker",
                preset=preset,
                file_outputs=[
                    api.EncodedFileOutput(
                        filepath=file_name,
                        azure=api.AzureBlobUpload(
                            account_name=os.environ["AZURE_ACCOUNT_NAME"],
                            account_key=os.environ["AZURE_KEY"],
                            container_name=os.environ["AZURE_CONTAINER_NAME"],
                        )
                    ),
                ],
            )

            # Configurable retry policy
            try:
                max_retries = int(os.getenv("EGRESS_MAX_RETRIES", "7"))
            except Exception:
                max_retries = 7
            try:
                retry_delay = float(os.getenv("EGRESS_RETRY_DELAY_SEC", "2"))
            except Exception:
                retry_delay = 2.0

            egress_info = None
            for attempt in range(max_retries):
                try:
                    egress_info = await lkapi.egress.start_room_composite_egress(egress_req)
                    if egress_info is not None:
                        break
                except Exception as e:
                    logger.warning(f"Egress not ready (attempt {attempt+1}/{max_retries}), retrying in {retry_delay} seconds: {e}")
                    await asyncio.sleep(retry_delay)

            if egress_info:
                egress_start_time = egress_info.started_at
                logger.info("Started egress at: " + str(egress_start_time))
                logger.info(f"Started audio egress with egress ID: {egress_info.egress_id}")
            else:
                msg = "Egress could not be started after retries"
                if REQUIRE_EGRESS_BEFORE_SPEAK:
                    logger.error(msg + "; aborting session because recording is mandatory.")
                    # Abort the job to enforce 'no recording, no interview'
                    raise RuntimeError("Required egress failed to start")
                else:
                    logger.error(msg + "; continuing without recording per configuration.")

        try:
            await run_multimodal_agent(ctx, participant, egress_start_time)
        except Exception as e:
            logger.error(f"[Entrypoint] Error in multimodal agent: {e}")
            raise
        finally:
            # Fix #11: flag was set but no action was taken; now logs clearly.
            # run_multimodal_agent owns its own cleanup; this guards against double-entry.
            if not entrypoint_cleanup_done:
                entrypoint_cleanup_done = True
                logger.info("[Entrypoint] Session ended — entrypoint exiting cleanly")

    logger.info("agent started")


async def run_multimodal_agent(ctx: JobContext, participant: rtc.RemoteParticipant, egress_start_ms: int):
    ### participant.identity is the id of the studies_participant_responses table
    participant_id = participant.identity
    
    logger.info("starting multimodal agent for " + participant_id)
    
    # Use async version with cached translations to avoid runtime translation cost
    study, questions, agent, participant_language = await fetch_study_and_questions_with_translations_async(participant_id)

    # Fix #16 / #18: guard against missing study, agent, or empty questions list.
    # supabase_async now returns (None, None, None, None) on critical DB failures.
    if study is None or agent is None:
        logger.error(
            f"[Startup] Cannot start session for participant {participant_id}: "
            f"study={study is not None}, agent={agent is not None}. Aborting."
        )
        raise RuntimeError(
            f"Missing study or agent configuration for participant {participant_id}"
        )
    if not questions:
        logger.warning(
            f"[Startup] Study {study.get('id')} has no questions — "
            f"agent will greet but cannot conduct a structured interview"
        )
        # Allow the session to continue so the agent can at least greet the participant
        questions = []

    # Log concise summaries to avoid heavy log overhead on shared CPU
    try:
        logger.info(f"Study: id={study.get('id')} language={study.get('language')}")
        logger.info(f"Questions loaded: count={len(questions)}")
    except Exception:
        logger.info("Study and questions loaded")
    
    # Cleanup tracking variables
    cleanup_done = False
    cleanup_started = False  # Track if cleanup has started
    cleanup_lock = asyncio.Lock()
    background_tasks = []  # Track all background tasks
    multimodal_agent = None  # Will store the agent instance
    realtime_model = None  # Will store the model instance
    retry_handler = None  # Will store the retry handler
    
    # Flag to trigger cleanup from signal handler
    shutdown_requested = False
    
    # Get the current event loop for the signal handler
    loop = asyncio.get_running_loop()
    
    # Create question tracker for real-time progress tracking
    tracker = QuestionTracker(ctx, participant_id, len(questions))
    
    # Create the interview prompt
    prompt = create_interview_guide(study, questions, agent, participant_language)
    base_prompt = prompt  # Stored for memory engine mid-interview instruction updates
    _memory_ctx_string = ""  # Latest context block from InterviewMemoryEngine
    _branch_ctx_string = ""  # Accumulated instruction block from BranchingEngine rules
    _skip_ctx_string = ""   # Accumulated "do not re-ask" notices from Smart Skip
    _MAX_BRANCH_CTX_CHARS = 2000  # Cap to avoid token-limit overflow
    _MAX_SKIP_CTX_CHARS = 1500   # Cap for smart-skip instruction block
    # Locks for shared mutable state
    _skip_ctx_lock = asyncio.Lock()       # guards _skip_ctx_string reads/writes
    _transition_lock = asyncio.Lock()     # prevents double-completion in _handle_question_transition

    realtime_model = openai.realtime.RealtimeModel(
        turn_detection=openai.realtime.ServerVadOptions(
            threshold=0.5,
            prefix_padding_ms=300,
            silence_duration_ms=2000
        ),
        instructions=(
            prompt
        ),
        modalities=["audio", "text"]
    )
    multimodal_agent = MultimodalAgent(model=realtime_model)
    
    # Prepare language information for matcher initialization
    # Extract languages early but don't block on translation
    try:
        participant_lang = (participant_language or study.get('language') or 'en')
        study_lang = study.get('language') or 'en'
    except Exception:
        participant_lang = 'en'
        study_lang = 'en'

    # ─────────────────────────────────────────────────────────────────────────
    # 🧩 Modular Engine Integration — Sentiment Analysis + Conditional Branching
    # ─────────────────────────────────────────────────────────────────────────
    # Two new engines plug into the interview flow here:
    #
    #   SentimentEngine  — scores every participant utterance in real-time using
    #                      GPT-4o-mini. Result: label (POSITIVE / NEUTRAL / NEGATIVE)
    #                      + a score from -1.0 to +1.0 stored in InterviewContext.
    #
    #   BranchingEngine  — reads the latest sentiment score AFTER SentimentEngine runs
    #                      and evaluates per-study branching rules (stored in the
    #                      `branching_rules` JSON column on studies_questions).
    #                      Can skip questions, insert follow-ups, or jump to a target.
    #
    # Registration order matters: SentimentEngine MUST be registered before
    # BranchingEngine so the score is available when branching conditions are evaluated.
    #
    # The orchestrator is initialized in the background (non-blocking) so it does
    # not delay agent startup. Engine events are forwarded to the frontend via the
    # existing LiveKit data channel (same path as question tracking events).
    #
    # 📖 Full testing guide: src/convo_backend/analyze/engines/orchestrator.py
    # 🗄  Database migration:  src/convo_backend/analyze/engines/migration.sql
    # ─────────────────────────────────────────────────────────────────────────

    # NEW: Initialize modular engine orchestrator.
    # Must come after language extraction so InterviewContext gets correct language values.
    # SentimentEngine runs first (produces a score), BranchingEngine runs second (reads that score).
    orchestrator = InterviewOrchestrator()
    orchestrator.register_engine(SentimentEngine())    # real-time tone analysis
    orchestrator.register_engine(BranchingEngine())    # conditional question flow
    _memory_engine = InterviewMemoryEngine()
    orchestrator.register_engine(_memory_engine)       # per-question answer memory + context injection

    async def _push_llm_instructions() -> None:
        """Rebuild and push LLM session instructions: base + memory context + branch rules."""
        async with _skip_ctx_lock:
            combined = base_prompt + _memory_ctx_string + _branch_ctx_string + _skip_ctx_string
        try:
            if realtime_model and realtime_model.sessions:
                session = realtime_model.sessions[0]
                if hasattr(session, 'session_update'):
                    await session.session_update(instructions=combined)
                elif hasattr(session, 'session') and hasattr(session.session, 'update'):
                    await session.session.update(instructions=combined)
                elif hasattr(session, '_session') and hasattr(session._session, 'update'):
                    await session._session.update(instructions=combined)
                else:
                    # No known API variant found — instructions will not be updated this turn
                    logger.warning(
                        "[Instructions] No session.update method found on current session "
                        "— mid-interview instruction updates are unavailable for this SDK version"
                    )
        except Exception as _e:
            logger.debug(f"[Instructions] Session update skipped: {_e}")

    async def _on_memory_update(context_string: str) -> None:
        """Push updated interview memory into the LLM's live session instructions."""
        nonlocal _memory_ctx_string
        _memory_ctx_string = context_string
        await _push_llm_instructions()

    _memory_engine.set_context_update_callback(_on_memory_update)

    interview_context = InterviewContext(
        study_id=str(study.get('id', '')),
        study_language=study_lang,
        participant_language=participant_lang,
        participant_id=participant_id,
        questions=questions,
        total_questions=len(questions),
    )

    # Wire engine events to the existing LiveKit data channel so the frontend
    # receives sentiment updates and branch decisions in real-time.
    async def _send_engine_event(event: dict) -> None:
        await tracker.send_tracking_event(event)

    orchestrator.set_data_channel_callback(_send_engine_event)

    # Bug B+C fix: Wire BranchingEngine prompt-update callback.
    # When a rule fires (skipping questions or inserting follow-ups), the LLM's
    # session instructions are updated so it knows what NOT to ask and what new
    # follow-up question(s) it must ask.
    _branching_engine = orchestrator.get_engine("branching")
    if _branching_engine and hasattr(_branching_engine, 'set_prompt_update_callback'):
        async def _on_branch_update(instruction_update: str) -> None:
            """Append branch rule instructions into the LLM's live session instructions."""
            nonlocal _branch_ctx_string
            # Guard under _skip_ctx_lock: _push_llm_instructions reads
            # _branch_ctx_string under the same lock, so writes must be
            # protected too to prevent a data race on the string value.
            async with _skip_ctx_lock:
                _branch_ctx_string += instruction_update  # Rules accumulate; they don't cancel each other

                # Fix #7: Block-aware truncation — drop oldest complete blocks.
                # Previous code had `while len(blocks) > 1 ...` which exited early when only
                # one oversized block remained, leaving the full string untouched.
                if len(_branch_ctx_string) > _MAX_BRANCH_CTX_CHARS:
                    blocks = _branch_ctx_string.split("\n\n---")
                    while len("\n\n---".join(blocks)) > _MAX_BRANCH_CTX_CHARS:
                        if len(blocks) <= 1:
                            # Single block is itself oversized — hard-truncate at char boundary
                            _branch_ctx_string = blocks[0][:_MAX_BRANCH_CTX_CHARS]
                            break
                        blocks.pop(0)
                    else:
                        _branch_ctx_string = "\n\n---".join(blocks)

            # Call outside the lock — _push_llm_instructions acquires _skip_ctx_lock
            # itself to read the combined string; holding it here would deadlock.
            await _push_llm_instructions()
            # Bug C fix: register any new dynamic questions with the matcher so
            # the tracker can detect when the LLM asks them.
            if matcher is not None:
                for dq in orchestrator.get_dynamic_questions():
                    dq_idx = dq.get("_dynamic_index")
                    dq_text = dq.get("question", "").strip()
                    if dq_idx and dq_text and hasattr(matcher, 'add_dynamic_question'):
                        try:
                            result = matcher.add_dynamic_question(dq_text, dq_idx)
                            if asyncio.iscoroutine(result):
                                await result
                        except Exception as _dq_exc:
                            logger.warning(f"[Branching] Failed to register dynamic Q{dq_idx}: {_dq_exc}")
        _branching_engine.set_prompt_update_callback(_on_branch_update)
        logger.info("[Branching] Prompt-update callback wired to LLM session")

    # Initialize engines in the background — does NOT block agent startup.
    engine_init_task = asyncio.create_task(orchestrator.initialize(interview_context))
    background_tasks.append(engine_init_task)
    logger.info("[Engines] Orchestrator initialized: SentimentEngine + BranchingEngine + InterviewMemoryEngine")

    # Initialize matcher_future as None - will be set by background task
    matcher_future = None
    matcher = None  # Will hold the actual matcher once ready
    matcher_init_error = None  # Track initialization errors
    
    # Create async task for matcher initialization that runs in background
    async def initialize_matcher_async():
        """Initialize the semantic matcher in the background after agent starts."""
        nonlocal matcher, matcher_init_error
        try:
            logger.info("[MatcherInit] Starting background matcher initialization")
            start_time = time.time()
            
            # Import matcher module
            from convo_backend.analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
            
            # Build questions_for_matching using cached translations; translate only missing
            questions_for_matching = []
            is_translated = False
            logger.info(f"[MatcherInit] Language check: participant_lang='{participant_lang}', study_lang='{study_lang}'")

            if participant_lang != study_lang:
                # Prepare lists for selective translation
                to_translate_indices = []
                to_translate_texts = []

                for idx, q in enumerate(questions):
                    cached = q.get('translated_question') if isinstance(q, dict) else None
                    has_cache = bool(q.get('has_cached_translation')) if isinstance(q, dict) else False
                    target_lang = q.get('target_language') if isinstance(q, dict) else None

                    if has_cache and cached and (target_lang == participant_lang):
                        # Use cached translation
                        q_copy = dict(q)
                        q_copy['question'] = cached
                        questions_for_matching.append(q_copy)
                    else:
                        # Mark for runtime translation
                        to_translate_indices.append(idx)
                        to_translate_texts.append(q.get('question', ''))
                        # Placeholder; will fill after translation
                        questions_for_matching.append(dict(q))

                if to_translate_texts:
                    is_translated = True
                    logger.info(f"[MatcherInit] {len(to_translate_texts)} questions missing cached translation → runtime translating {study_lang}→{participant_lang}")
                    import time as _t
                    t0 = _t.time()
                    translator = await get_translator()
                    # Translate only missing subset using a temporary question list
                    minimal_list = [{'question': txt} for txt in to_translate_texts]
                    translated_subset = await translator.translate_questions(minimal_list, study_lang, participant_lang)
                    # Map translated text back into the correct positions
                    for i, trans in enumerate(translated_subset):
                        qi = to_translate_indices[i]
                        translated_text = trans.get('question') if isinstance(trans, dict) else None
                        if translated_text:
                            questions_for_matching[qi]['question'] = translated_text
                    logger.info(f"[MatcherInit] Runtime translation completed in {(_t.time()-t0):.2f}s")
                else:
                    logger.info("[MatcherInit] All questions had cached translations; no runtime translation needed")
            else:
                # Same language: use original questions directly
                questions_for_matching = [dict(q) for q in questions]
            
            # Build/get matcher - now uses translated questions when needed
            # Pass translation flag to matcher for threshold adjustments
            import os
            # Fix #12 + #25: Save current env values before mutating os.environ so
            # they can be restored unconditionally in the finally block. Without this,
            # mutations persist into subsequent jobs or after a timeout-abort.
            _ENV_THRESHOLD_KEYS = [
                'OPENAI_SIMILARITY_THRESHOLD',
                'OPENAI_SIMILARITY_THRESHOLD_NON_EN',
                'OPENAI_GAP_DELTA',
                'OPENAI_GAP_DELTA_NON_EN',
            ]
            _saved_env = {k: os.environ.get(k) for k in _ENV_THRESHOLD_KEYS}

            try:
                if is_translated:
                    distant_languages = {'hi', 'ar', 'zh', 'ja', 'ko', 'th', 'he', 'fa', 'ur', 'bn', 'ta', 'te'}
                    very_distant_languages = {'yue', 'zh', 'ja', 'ar'}

                    is_very_distant = (study_lang in very_distant_languages or participant_lang in very_distant_languages)
                    is_distant = (study_lang in distant_languages or participant_lang in distant_languages)

                    if 'yue' in [study_lang, participant_lang]:
                        os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.30'
                        os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.28'
                        os.environ['OPENAI_GAP_DELTA'] = '0.0'
                        os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.0'
                        logger.info(f"[MatcherInit] Cantonese ({study_lang}→{participant_lang}): very relaxed thresholds (0.30/0.28, gap: disabled)")
                    elif is_very_distant:
                        os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.35'
                        os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.33'
                        os.environ['OPENAI_GAP_DELTA'] = '0.025'
                        os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.015'
                        logger.info(f"[MatcherInit] Very distant language ({study_lang}→{participant_lang}): relaxed thresholds (0.35/0.33, gap: 0.025/0.015)")
                    elif is_distant:
                        os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.40'
                        os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.38'
                        os.environ['OPENAI_GAP_DELTA'] = '0.03'
                        os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.02'
                        logger.info(f"[MatcherInit] Distant language ({study_lang}→{participant_lang}): relaxed thresholds (0.40/0.38, gap: 0.03/0.02)")
                    else:
                        os.environ['OPENAI_GAP_DELTA'] = '0.04'
                        os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.03'
                        logger.info(f"[MatcherInit] Translation ({study_lang}→{participant_lang}): relaxed gap deltas (0.04/0.03)")

                # Matcher init (moved inside try so finally always runs)
                # (block continues below — see "Initialize the matcher" comment)

            # NB: we do NOT restore here; restoration happens after matcher init
            # in the finally below so the matcher reads the adjusted values.
            except Exception:
                pass  # threshold mutation errors are non-fatal; proceed with defaults

            # Initialize the matcher with timeout protection and timing.
            # Fix #12 + #25: wrap in try/finally so os.environ is ALWAYS restored
            # regardless of success, timeout, or unexpected exception.
            try:
                timeout_seconds = float(os.getenv('MATCHER_INIT_TIMEOUT', '15.0'))
                logger.info(f"[MatcherInit] Initializing matcher with {timeout_seconds}s timeout")
                import time as _t
                t_matcher_start = _t.time()

                try:
                    study_id = study.get('id') if isinstance(study, dict) else None
                except Exception:
                    study_id = None

                precomputed = None
                if study_id:
                    try:
                        t_ec_start = _t.time()
                        precomputed, provider_name, model_name = await get_or_create_question_embeddings(
                            study_id=study_id,
                            target_language=participant_lang,
                            questions=questions_for_matching,
                        )
                        logger.info(f"[EmbCache] Ready precomputed embeddings in {(_t.time()-t_ec_start):.2f}s (provider={provider_name}, model={model_name})")
                    except Exception as e:
                        logger.warning(f"[EmbCache] Failed to get precomputed embeddings (will let matcher embed): {e}")
                        precomputed = None

                matcher = await asyncio.wait_for(
                    get_semantic_matcher_enhanced_async(
                        questions_for_matching,
                        0.65,
                        participant_lang,
                        participant_lang,  # Both in participant's language after translation
                        precomputed_embeddings=precomputed,
                    ),
                    timeout=timeout_seconds,
                )
                elapsed = time.time() - start_time
                logger.info(f"[MatcherInit] Matcher initialization completed in {elapsed:.2f}s (matcher call {(_t.time()-t_matcher_start):.2f}s)")
                return matcher

            except asyncio.TimeoutError:
                elapsed = time.time() - start_time
                logger.warning(f"[MatcherInit] Matcher initialization timed out after {elapsed:.2f}s")
                logger.warning("[MatcherInit] Agent will continue with fallback keyword detection only")
                return None

            finally:
                # Restore env vars whether init succeeded, timed out, or raised
                for k, v in _saved_env.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v
                logger.debug("[MatcherInit] Restored original threshold env vars")

        except Exception as e:
            logger.error(f"[MatcherInit] Failed to initialize matcher: {e}", exc_info=True)
            matcher_init_error = e
            raise
    
    # Track state for question monitoring
    current_question = None
    questions_asked = set()
    questions_completed = set()
    last_agent_speech = ""
    questions_answered_by_user = set()  # Smart Skip — questions the user pre-answered
    last_user_speech = ""               # Deduplication guard for user speech events
    # Track per-expected-index acceptance smoothing for non-English
    expected_max_scores = {}
    expected_attempts = {}

    # ── Fix #27: Shared question-transition helper ─────────────────────────────
    # Previously duplicated verbatim in both the fallback and semantic detection
    # branches. Now extracted once so fixes apply everywhere automatically.
    async def _handle_question_transition(prev_q: int, new_q: int) -> None:
        """
        Called when the agent transitions from prev_q to new_q.
        Marks prev_q completed, finalizes its memory summary, and syncs context.
        Guards against double-completion when rapid transitions fire concurrently.
        """
        async with _transition_lock:
            if not prev_q or prev_q == new_q or prev_q in questions_completed:
                return
            if prev_q not in questions_asked:
                logger.warning(f"[QuestionTracker] Skipping completion for Q{prev_q} - was never started")
                return

            logger.info(f"[QuestionTracker] Question {prev_q} completed (transition to Q{new_q})")
            asyncio.create_task(tracker.mark_question_completed(prev_q))
            questions_completed.add(prev_q)
            if interview_context:
                async with interview_context._lock:
                    interview_context.questions_completed.add(prev_q)

        _mem = orchestrator.get_engine("memory")
        if _mem is not None and interview_context:
            _prev_q_text = (
                questions[prev_q - 1].get('question', '')
                if prev_q <= len(questions) else ''
            )
            _t = asyncio.create_task(
                _mem.finalize_question_summary(prev_q, _prev_q_text, interview_context)
            )
            _t.add_done_callback(lambda t: (
                logger.warning(f"[Memory] finalize_question_summary failed: {t.exception()}")
                if not t.cancelled() and t.exception() else None
            ))

    # Handler for when agent speaks
    def on_agent_speech_committed(msg):
        """Handle agent speech events for question tracking with non-blocking compute"""
        nonlocal current_question, questions_asked, questions_completed, last_agent_speech
        
        logger.info(f"[QuestionTracker] Speech event received - cleanup_started={cleanup_started}")
        
        # Don't process if cleanup has started
        if cleanup_started:
            logger.info("[QuestionTracker] Ignoring speech - cleanup in progress")
            return

        agent_text = msg.content if hasattr(msg, 'content') else str(msg)
        logger.info(f"[QuestionTracker] Extracted text length: {len(agent_text)}")
        
        # Sanitize for logging to prevent PII exposure
        logger.info(f"[QuestionTracker] Agent speech: {sanitize_for_logging(agent_text, 80)}")

        if agent_text == last_agent_speech:
            logger.info("[QuestionTracker] Skipping duplicate speech")
            return
        last_agent_speech = agent_text
        
        logger.info(f"[QuestionTracker] Processing speech for question detection")

        async def _process_agent_speech():
            nonlocal current_question, questions_asked, questions_completed, matcher
            logger.info("[QuestionTracker] Starting async speech processing")
            
            try:
                # Fix #23: use asyncio.shield so wait_for timeout doesn't cancel
                # the underlying init task. Also handle already-failed futures
                # without re-raising misleadingly as "timeout".
                matcher_ready = False
                if matcher_future is not None:
                    if matcher_future.done():
                        # Task already settled — check for exception
                        exc = matcher_future.exception() if not matcher_future.cancelled() else None
                        if exc:
                            logger.warning(
                                f"[QuestionTracker] Matcher previously failed ({type(exc).__name__}: {exc}) "
                                f"— using fallback keyword detection"
                            )
                        else:
                            matcher_ready = (matcher is not None)
                            if matcher_ready:
                                logger.info("[QuestionTracker] Matcher already ready")
                    else:
                        try:
                            logger.info("[QuestionTracker] Waiting for matcher initialization...")
                            # shield prevents cancelling the init task when wait_for times out
                            await asyncio.wait_for(asyncio.shield(matcher_future), timeout=5.0)
                            matcher_ready = (matcher is not None)
                            if matcher_ready:
                                logger.info("[QuestionTracker] Matcher is ready")
                        except asyncio.TimeoutError:
                            logger.warning("[QuestionTracker] Matcher initialization timeout — using fallback")
                        except Exception as e:
                            logger.warning(
                                f"[QuestionTracker] Matcher initialization failed ({type(e).__name__}: {e}) "
                                f"— using fallback"
                            )
                else:
                    logger.info("[QuestionTracker] Matcher not yet initialized — using fallback")
                
                # If matcher not ready, use fallback behavior
                if not matcher_ready:
                    logger.info("[QuestionTracker] Using fallback question detection")
                    # Simple keyword-based fallback for critical questions
                    detected_question = None
                    agent_lower = agent_text.lower()
                    
                    # Check for common question patterns
                    question_keywords = [
                        ("question 1", 1), ("first question", 1),
                        ("question 2", 2), ("second question", 2),
                        ("question 3", 3), ("third question", 3),
                        ("question 4", 4), ("fourth question", 4),
                        ("question 5", 5), ("fifth question", 5),
                        ("final question", len(questions)), ("last question", len(questions))
                    ]
                    
                    for keyword, q_num in question_keywords:
                        if keyword in agent_lower and q_num <= len(questions):
                            detected_question = q_num
                            logger.info(f"[QuestionTracker] Fallback detected question {q_num} via keyword '{keyword}'")
                            break
                    
                    # Process detected question from fallback (fix #27: use shared helper)
                    if detected_question:
                        if detected_question not in questions_asked:
                            logger.info(f"[QuestionTracker] Question {detected_question} started (fallback)")
                            asyncio.create_task(tracker.mark_question_started(detected_question))
                            questions_asked.add(detected_question)
                            if interview_context:
                                async with interview_context._lock:
                                    interview_context.questions_asked.add(detected_question)
                            await _handle_question_transition(current_question, detected_question)
                            current_question = detected_question
                    return  # Exit early for fallback
                
                # Matcher is ready - use normal processing
                from os import getenv
                try:
                    th_en = float(getenv('QUESTION_MATCHER_THRESHOLD', '0.65'))
                except Exception:
                    th_en = 0.65
                try:
                    th_non_en = float(getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', '0.56'))
                except Exception:
                    th_non_en = 0.56
                is_english = (participant_lang or 'en').lower().startswith('en')
                lang_threshold = th_en if is_english else th_non_en
                
                logger.info(f"[QuestionTracker] Language: {participant_lang}, Threshold: {lang_threshold}")

                # Compute expected question index
                expected_idx = 1 if current_question is None else current_question + 1
                
                logger.info(f"[QuestionTracker] Checking for question match (expected_idx={expected_idx})")

                # Combine three exclusion sources (computed once, used by both branches):
                #   already_asked   — questions the agent already presented
                #   smart_skip      — questions the user voluntarily answered early
                #   branch_skipped  — questions the BranchingEngine decided to skip
                already_asked_indices = questions_asked.copy()
                smart_skip_indices = questions_answered_by_user.copy()
                branch_skipped = orchestrator.get_questions_to_skip()
                all_excluded = already_asked_indices | smart_skip_indices | branch_skipped
                logger.info(
                    f"[QuestionTracker] Excluding {len(already_asked_indices)} asked + "
                    f"{len(smart_skip_indices)} smart-skipped + "
                    f"{len(branch_skipped)} branch-skipped = {len(all_excluded)} total"
                )
                if smart_skip_indices:
                    logger.info(f"[SmartSkip] User pre-answered: {sorted(smart_skip_indices)}")

                # Use the standard matcher method that works with both old and new implementations
                try:
                    # Check if matcher has async method (universal) or sync method (enhanced)
                    if hasattr(matcher, 'find_question_in_speech_async'):
                        logger.info("[QuestionTracker] Using async matcher method")
                        detected_question = await matcher.find_question_in_speech_async(
                            agent_text,
                            exclude_indices=all_excluded,
                        )
                    else:
                        logger.info("[QuestionTracker] Using sync matcher method via thread")
                        detected_question = await asyncio.to_thread(
                            matcher.find_question_in_speech, agent_text, all_excluded
                        )
                except Exception as e:
                    logger.warning(f"[QuestionTracker] Error detecting question: {e}")
                    detected_question = None
                
                logger.info(f"[QuestionTracker] Detection result: {detected_question}")

                # Let the loop breathe between heavy steps
                await asyncio.sleep(0)

                # Only check for follow-up if no main question was detected and matcher is available
                is_follow_up = False
                if not detected_question and matcher:
                    try:
                        if hasattr(matcher, 'is_follow_up_question'):
                            is_follow_up = await asyncio.to_thread(matcher.is_follow_up_question, agent_text)
                    except Exception:
                        is_follow_up = False

                # Log when we detect a potential main question but don't match it
                if not detected_question and not is_follow_up:
                    if any(keyword in agent_text.lower() for keyword in [
                        "patty", "toppings", "sauce", "component", "one word", "compare", "suggest", "adding", "removing"
                    ]):
                        logger.warning(f"[QuestionTracker] Potential missed question detection: {agent_text[:100]}...")

                if detected_question:
                    # New main question detected (fix #27: use shared helper)
                    if detected_question not in questions_asked:
                        logger.info(f"[QuestionTracker] Question {detected_question} started (semantic match)")
                        asyncio.create_task(tracker.mark_question_started(detected_question))
                        questions_asked.add(detected_question)
                        if interview_context:
                            async with interview_context._lock:
                                interview_context.questions_asked.add(detected_question)
                        await _handle_question_transition(current_question, detected_question)
                        current_question = detected_question

                elif is_follow_up and current_question:
                    logger.debug(f"[QuestionTracker] Follow-up for question {current_question}")
                    
            except Exception as e:
                logger.error(f"[QuestionTracker] Error in speech processing: {e}", exc_info=True)

        # Schedule heavy processing in the background to avoid event loop blocking
        logger.info("[QuestionTracker] Creating async task for speech processing")
        try:
            # Prune completed tasks to prevent unbounded memory growth
            background_tasks[:] = [t for t in background_tasks if not t.done()]
            task = asyncio.create_task(_process_agent_speech())
            background_tasks.append(task)
            logger.info(f"[QuestionTracker] Task created and added to background_tasks (total: {len(background_tasks)})")
        except Exception as e:
            logger.error(f"[QuestionTracker] Failed to create async task: {e}")
    
    # Handler for when agent speech is interrupted
    def on_agent_speech_interrupted(msg):
        """Handle interrupted speech"""
        # Don't process if cleanup has started
        if cleanup_started:
            return
        logger.debug("[QuestionTracker] Agent speech interrupted")

    # NEW: Handler for participant speech.
    # Two background tasks run in parallel every time the user finishes speaking:
    #   1. Engine pipeline  — SentimentEngine scores the utterance, BranchingEngine
    #      evaluates rules and may skip / insert questions for the next turn.
    #   2. Smart Skip       — checks whether the user's response already covered a
    #      future question, so the agent can skip it gracefully.
    def on_user_speech_committed(msg):
        """Handle participant speech: run engines + Smart Skip detection."""
        nonlocal questions_answered_by_user, last_user_speech

        if cleanup_started:
            return

        user_text = msg.content if hasattr(msg, 'content') else str(msg)

        # Ignore noise — very short utterances are rarely real answers
        if not user_text or len(user_text.strip()) < 20:
            return
        if user_text == last_user_speech:
            return
        last_user_speech = user_text

        # Snapshot shared state NOW (synchronously, before any async awaits).
        # The agent may advance to the next question while the skip-detection
        # task waits for matcher initialisation (up to 3 s).  If we read
        # `current_question` or `questions_asked` inside the task after those
        # awaits, Q2 may already be in `questions_asked` and in `current_question`,
        # which causes: (a) Q2 being excluded from detection, and (b) Q2 being
        # silently discarded by `newly_answered.discard(current_question)`.
        _current_q_snapshot: int | None = current_question
        _exclude_snapshot: set = (
            questions_asked | questions_answered_by_user | orchestrator.get_questions_to_skip()
        )

        logger.info(f"[UserSpeech] Processing participant response ({len(user_text)} chars)")

        # ── Task 1: Sentiment + Branching engines ──────────────────────────────
        async def _run_engines_on_user_speech():
            """Pass the utterance to all registered engines in order."""
            try:
                # Fix #24: write shared state under lock — bare attribute assignment
                # was a data race with engines that read current_question_index under lock.
                if interview_context and current_question is not None:
                    async with interview_context._lock:
                        interview_context.current_question_index = current_question
                engine_results = await orchestrator.on_user_speech(user_text)
                for r in engine_results:
                    if r.success and not r.data.get("skipped"):
                        logger.info(f"[Engines] {r.engine_name}: {r.data}")
            except Exception as e:
                logger.warning(f"[Engines] Error processing user speech: {e}")

        # engine_task is captured by the _detect_answered_questions closure below.
        # Initialise to None so the closure sees a defined variable even if task
        # creation fails in the except branch.
        engine_task = None
        try:
            background_tasks[:] = [t for t in background_tasks if not t.done()]
            engine_task = asyncio.create_task(_run_engines_on_user_speech())
            background_tasks.append(engine_task)
        except Exception as e:
            logger.error(f"[Engines] Failed to create engine task: {e}")

        # ── Task 2: Smart Skip — detect pre-answered future questions ──────────
        async def _detect_answered_questions():
            """Check if user's response implicitly answers any upcoming questions."""
            nonlocal questions_answered_by_user, matcher, _skip_ctx_string
            try:
                # Fix #23: use shield + done-check for matcher_future
                if matcher_future is not None:
                    if matcher_future.done():
                        if matcher_future.cancelled() or matcher_future.exception():
                            logger.debug("[SmartSkip] Matcher previously failed — skipping")
                            return
                    else:
                        try:
                            await asyncio.wait_for(asyncio.shield(matcher_future), timeout=3.0)
                        except (asyncio.TimeoutError, Exception):
                            logger.debug("[SmartSkip] Matcher not ready — skipping detection")
                            return

                if matcher is None:
                    return

                # Wait for the engine task (sentiment + branching) to complete so
                # that any branch-skip decisions made on THIS utterance are visible
                # before we compute the exclusion set. Without this, a branch rule
                # that skips Q5 on this turn would not be in the exclusion set and
                # Smart Skip could incorrectly mark Q5 as "answered by user".
                if engine_task is not None:
                    try:
                        await asyncio.wait_for(asyncio.shield(engine_task), timeout=2.0)
                    except (asyncio.TimeoutError, Exception):
                        logger.debug("[SmartSkip] Engine task wait timed out — proceeding with snapshot")

                # Start from the snapshot (captured before any async gap) then add
                # any branch-skips that the engine task may have just written.
                exclude_from_detection = _exclude_snapshot | orchestrator.get_questions_to_skip()

                if hasattr(matcher, 'detect_answered_questions'):
                    from os import getenv
                    try:
                        smart_skip_threshold = float(getenv('SMART_SKIP_THRESHOLD', '0.55'))
                    except Exception:
                        smart_skip_threshold = 0.55

                    newly_answered = await matcher.detect_answered_questions(
                        user_text,
                        exclude_indices=exclude_from_detection,
                        threshold=smart_skip_threshold,
                    )

                    if newly_answered:
                        # Fix #17: use discard on a guaranteed mutable set — .remove()
                        # could fail if detect_answered_questions returns a frozenset.
                        newly_answered = set(newly_answered)
                        # Discard the question that was active when the user spoke
                        # (snapshot), NOT current_question which may have advanced.
                        newly_answered.discard(_current_q_snapshot)

                        if newly_answered:
                            questions_answered_by_user.update(newly_answered)
                            logger.info(f"[SmartSkip] User pre-answered questions: {sorted(newly_answered)}")
                            logger.info(f"[SmartSkip] Total to skip: {sorted(questions_answered_by_user)}")

                            # Sync to shared context so engines and get_all_skipped() can see them
                            if interview_context:
                                async with interview_context._lock:
                                    interview_context.questions_skipped_by_user.update(newly_answered)

                            # ── FIX (backtracking bug) ────────────────────────────────────────
                            # The root cause: the LLM's *conversation history* shows these
                            # questions were never explicitly asked or answered, so after
                            # finishing a later question it backtracks and asks the skipped one.
                            #
                            # Fix: inject a synthetic assistant turn into the conversation
                            # history for each skipped question. This creates an explicit
                            # "already covered" record that the LLM cannot ignore regardless
                            # of whatever instructions are pushed via session.update().
                            for q_idx in sorted(newly_answered):
                                q_text = (
                                    questions[q_idx - 1].get('question', f'Question {q_idx}')
                                    if q_idx <= len(questions) else f'Question {q_idx}'
                                )
                                ack = (
                                    f"The participant already addressed question {q_idx} "
                                    f'("{q_text[:60]}") in their previous response. '
                                    f"I have noted this and will not ask it again."
                                )
                                try:
                                    if realtime_model and realtime_model.sessions:
                                        realtime_model.sessions[0].conversation.item.create(
                                            llm.ChatMessage(role="assistant", content=ack)
                                        )
                                        logger.info(
                                            f"[SmartSkip] Injected synthetic history item for Q{q_idx} "
                                            f"— backtracking prevention active"
                                        )
                                except Exception as _inj_exc:
                                    logger.debug(
                                        f"[SmartSkip] Could not inject synthetic item for Q{q_idx}: {_inj_exc}"
                                    )
                            # ─────────────────────────────────────────────────────────────────

                            # Also update session instructions (belt-and-suspenders)
                            skip_lines = [
                                "\n\n---",
                                "## Smart Skip — Already Answered by Participant",
                                "The participant already addressed the following question(s) in an earlier response.",
                                "Do NOT ask these questions again — they have been covered:",
                            ]
                            for q_idx in sorted(newly_answered):
                                q_text = (
                                    questions[q_idx - 1].get('question', f'Question {q_idx}')
                                    if q_idx <= len(questions) else f'Question {q_idx}'
                                )
                                skip_lines.append(f'  - Q{q_idx}: "{q_text[:80]}" — already covered, skip it.')
                            skip_lines.append("---")
                            new_skip_block = "\n".join(skip_lines)
                            # Guard against concurrent _push_llm_instructions reads
                            async with _skip_ctx_lock:
                                _skip_ctx_string += new_skip_block

                                # Fix #8: cap _skip_ctx_string to prevent unbounded growth
                                if len(_skip_ctx_string) > _MAX_SKIP_CTX_CHARS:
                                    # Trim oldest complete "---" blocks, mirroring branch ctx logic
                                    skip_blocks = _skip_ctx_string.split("\n\n---")
                                    while len("\n\n---".join(skip_blocks)) > _MAX_SKIP_CTX_CHARS:
                                        if len(skip_blocks) <= 1:
                                            _skip_ctx_string = skip_blocks[0][:_MAX_SKIP_CTX_CHARS]
                                            break
                                        skip_blocks.pop(0)
                                    else:
                                        _skip_ctx_string = "\n\n---".join(skip_blocks)

                            await _push_llm_instructions()

                            await tracker.send_tracking_event({
                                "type": "smart_skip_detected",
                                "participantId": tracker.anonymous_id,
                                "questionsAnswered": sorted(newly_answered),
                                "totalSkipped": len(questions_answered_by_user),
                                "timestamp": datetime.now().isoformat(),
                            })

            except Exception as e:
                logger.warning(f"[SmartSkip] Error detecting answered questions: {e}")

        try:
            background_tasks[:] = [t for t in background_tasks if not t.done()]
            skip_task = asyncio.create_task(_detect_answered_questions())
            background_tasks.append(skip_task)
        except Exception as e:
            logger.error(f"[SmartSkip] Failed to create detection task: {e}")

    # Setup signal handlers for graceful shutdown
    def handle_shutdown_signal(signum, frame):
        """Handle SIGTERM and SIGINT for graceful shutdown"""
        nonlocal shutdown_requested
        logger.info(f"[Cleanup] Received signal {signum}, scheduling cleanup")
        shutdown_requested = True
        # Use call_soon_threadsafe to schedule cleanup in the event loop from signal context
        if loop and not loop.is_closed():
            loop.call_soon_threadsafe(lambda: asyncio.create_task(cleanup_agent_and_connections()))
    
    # Comprehensive cleanup function
    async def _cleanup_agent_and_connections_impl():
        """Centralized cleanup function for all resources"""
        nonlocal cleanup_done, cleanup_started, multimodal_agent, realtime_model, retry_handler, background_tasks
        
        async with cleanup_lock:
            if cleanup_done:
                logger.info("[Cleanup] Already cleaned up, skipping")
                return
            
            logger.info("[Cleanup] Starting comprehensive cleanup sequence")
            cleanup_started = True  # Mark that cleanup has started
            cleanup_done = True
            
            try:
                # Step 1: Cancel all background tasks
                if background_tasks:
                    logger.info(f"[Cleanup] Cancelling {len(background_tasks)} background tasks")
                    for task in background_tasks:
                        if not task.done():
                            task.cancel()
                    # Wait for all tasks to complete with timeout
                    try:
                        await asyncio.wait_for(
                            asyncio.gather(*background_tasks, return_exceptions=True),
                            timeout=5.0
                        )
                    except asyncio.TimeoutError:
                        logger.warning("[Cleanup] Background tasks cleanup timeout")

                # Step 1.4: Fix #6 — finalize the last question's memory summary.
                # The last question has no successor so its transition is never detected
                # by on_agent_speech_committed. Without this, the final answer is silently
                # excluded from the interview memory report.
                try:
                    if current_question and current_question not in questions_completed:
                        _mem = orchestrator.get_engine("memory")
                        if _mem is not None and interview_context:
                            _last_q_text = (
                                questions[current_question - 1].get('question', '')
                                if current_question <= len(questions) else ''
                            )
                            logger.info(
                                f"[Cleanup] Finalizing summary for last question Q{current_question}"
                            )
                            await asyncio.wait_for(
                                _mem.finalize_question_summary(
                                    current_question, _last_q_text, interview_context
                                ),
                                timeout=5.0,
                            )
                except Exception as e:
                    logger.warning(f"[Cleanup] Error finalizing last question summary: {e}")

                # Step 1.5: Shut down modular engines gracefully before stopping the agent.
                # Engines flush final sentiment aggregates and release any open API connections.
                try:
                    logger.info("[Cleanup] Shutting down analysis engines")
                    await orchestrator.shutdown()
                except Exception as e:
                    logger.warning(f"[Cleanup] Engine shutdown error: {e}")

                # Step 2: Remove event handlers
                if multimodal_agent:
                    try:
                        logger.info("[Cleanup] Removing agent event handlers")
                        multimodal_agent.off("agent_speech_committed", on_agent_speech_committed)
                        multimodal_agent.off("agent_speech_interrupted", on_agent_speech_interrupted)
                        multimodal_agent.off("user_speech_committed", on_user_speech_committed)
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error removing event handlers: {e}")
                
                # Step 3: Close OpenAI RealtimeModel sessions FIRST (before stopping agent)
                # This prevents the agent from trying to push audio to closed channels
                if realtime_model:
                    try:
                        logger.info("[Cleanup] Closing OpenAI RealtimeModel sessions")
                        if hasattr(realtime_model, 'sessions'):
                            for session in realtime_model.sessions:
                                try:
                                    # First close the send channel to stop outgoing messages
                                    if hasattr(session, '_send_ch') and session._send_ch and not session._send_ch.closed:
                                        session._send_ch.close()
                                    
                                    # Cancel any running tasks in the session
                                    if hasattr(session, '_main_task') and asyncio.isfuture(session._main_task):
                                        if not session._main_task.done():
                                            session._main_task.cancel()
                                    
                                    # Close WebSocket if present
                                    if hasattr(session, '_ws') and session._ws:
                                        if hasattr(session._ws, 'close'):
                                            await session._ws.close()
                                    
                                    # Then close the session itself
                                    if hasattr(session, 'close'):
                                        await session.close()
                                    elif hasattr(session, 'aclose'):
                                        await session.aclose()
                                    elif hasattr(session, 'disconnect'):
                                        await session.disconnect()
                                except Exception as e:
                                    logger.warning(f"[Cleanup] Error closing session: {e}")
                        
                        # Close the model itself
                        if hasattr(realtime_model, 'close'):
                            await realtime_model.close()
                        elif hasattr(realtime_model, 'aclose'):
                            await realtime_model.aclose()
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error closing realtime model: {e}")
                    finally:
                        # Clear the model reference to prevent further access
                        realtime_model = None
                
                # Step 4: Stop the MultimodalAgent (AFTER closing RealtimeModel to prevent ChanClosed errors)
                if multimodal_agent:
                    try:
                        logger.info("[Cleanup] Stopping MultimodalAgent")
                        
                        # First, cancel the agent's internal tasks if accessible
                        # The actual task is _main_atask (not _main_task which is the function)
                        tasks_to_cancel = []
                        if hasattr(multimodal_agent, '_main_atask') and multimodal_agent._main_atask:
                            tasks_to_cancel.append(('_main_atask', multimodal_agent._main_atask))
                        if hasattr(multimodal_agent, '_update_state_task') and multimodal_agent._update_state_task:
                            tasks_to_cancel.append(('_update_state_task', multimodal_agent._update_state_task))
                        if hasattr(multimodal_agent, '_read_micro_atask') and multimodal_agent._read_micro_atask:
                            tasks_to_cancel.append(('_read_micro_atask', multimodal_agent._read_micro_atask))
                        
                        for task_name, task in tasks_to_cancel:
                            if asyncio.isfuture(task) and not task.done():
                                logger.debug(f"[Cleanup] Cancelling agent task: {task_name}")
                                task.cancel()
                                try:
                                    await asyncio.wait_for(task, timeout=0.5)
                                except (asyncio.TimeoutError, asyncio.CancelledError, ChanClosed):
                                    # Expected when stopping early
                                    pass
                                except Exception as e:
                                    logger.debug(f"[Cleanup] Error cancelling {task_name}: {e}")
                        
                        # Then call the stop method
                        if hasattr(multimodal_agent, 'stop'):
                            try:
                                await multimodal_agent.stop()
                            except ChanClosed:
                                logger.debug("[Cleanup] Channel already closed when stopping agent")
                            except Exception as e:
                                logger.warning(f"[Cleanup] Error in agent.stop(): {e}")
                        elif hasattr(multimodal_agent, 'close'):
                            try:
                                await multimodal_agent.close()
                            except ChanClosed:
                                logger.debug("[Cleanup] Channel already closed when closing agent")
                            except Exception as e:
                                logger.warning(f"[Cleanup] Error in agent.close(): {e}")
                        elif hasattr(multimodal_agent, 'aclose'):
                            try:
                                await multimodal_agent.aclose()
                            except ChanClosed:
                                logger.debug("[Cleanup] Channel already closed when async closing agent")
                            except Exception as e:
                                logger.warning(f"[Cleanup] Error in agent.aclose(): {e}")
                            
                        # Give a moment for the agent to fully stop
                        await asyncio.sleep(0.1)
                        
                    except ChanClosed:
                        logger.info("[Cleanup] Agent channel already closed - normal for early termination")
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error stopping agent: {e}")
                    finally:
                        # Clear the agent reference to prevent further access
                        multimodal_agent = None
                
                # Step 5: Remove retry handler
                if retry_handler:
                    try:
                        logger.info("[Cleanup] Removing OpenAI retry handler")
                        logging.getLogger('livekit.plugins.openai.realtime').removeHandler(retry_handler)
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error removing retry handler: {e}")
                
                # Step 6: Final state sync if tracker is available
                try:
                    await tracker.sync_state()
                except Exception as e:
                    logger.warning(f"[Cleanup] Error in final state sync: {e}")
                
                logger.info("[Cleanup] Cleanup sequence completed successfully")
                
            except Exception as e:
                logger.error(f"[Cleanup] Unexpected error during cleanup: {e}")

    # Wire the session's cleanup closure into the module-level delegate so that
    # tests can import and patch `agent.cleanup_agent_and_connections`.
    global _active_cleanup_fn
    _active_cleanup_fn = _cleanup_agent_and_connections_impl

    # Register shutdown callback with context
    ctx.add_shutdown_callback(cleanup_agent_and_connections)
    
    # Register signal handlers AFTER all variables and functions are defined
    # This ensures cleanup_agent_and_connections is available when signals arrive
    signal.signal(signal.SIGTERM, handle_shutdown_signal)
    signal.signal(signal.SIGINT, handle_shutdown_signal)
    
    # Handle participant disconnection
    @ctx.room.on("participant_disconnected")
    def on_participant_disconnected(participant_obj: rtc.RemoteParticipant):
        """Handle participant disconnect events"""
        if participant_obj.identity == participant_id:
            logger.info(f"[Cleanup] Participant {participant_id} disconnected, triggering cleanup")
            asyncio.create_task(cleanup_agent_and_connections())
    
    # Handle room disconnection
    @ctx.room.on("disconnected")
    def on_room_disconnected():
        """Handle room disconnect events"""
        logger.info("[Cleanup] Room disconnected, triggering cleanup")
        asyncio.create_task(cleanup_agent_and_connections())
    
    # Start matcher initialization BEFORE registering event handlers.
    # If handlers are registered first, an early agent/user speech event that
    # arrives before matcher_future is assigned would see matcher_future=None
    # and silently skip Smart Skip for that utterance.
    logger.info("[QuestionTracker] Starting background matcher initialization")
    matcher_future = asyncio.create_task(initialize_matcher_async())
    background_tasks.append(matcher_future)

    # Register event handlers AFTER matcher_future is assigned so every
    # speech event that fires sees a valid (possibly pending) future.
    logger.info("[QuestionTracker] Registering speech event handlers")
    multimodal_agent.on("agent_speech_committed", on_agent_speech_committed)
    multimodal_agent.on("agent_speech_interrupted", on_agent_speech_interrupted)
    multimodal_agent.on("user_speech_committed", on_user_speech_committed)  # NEW: engines + smart skip
    logger.info(f"[QuestionTracker] Handlers registered for multimodal_agent: {type(multimodal_agent).__name__}")

    # Start the agent IMMEDIATELY to avoid timeout
    logger.info("[QuestionTracker] Starting multimodal agent")
    agent_start_time = time.time()
    multimodal_agent.start(ctx.room, participant)
    logger.info(f"[QuestionTracker] Agent started in {time.time() - agent_start_time:.2f} seconds")
    
    # Override the agent's response method to check cleanup status
    original_session = realtime_model.sessions[0] if hasattr(realtime_model, 'sessions') and realtime_model.sessions else None
    if original_session and hasattr(original_session, 'response'):
        original_response_create = original_session.response.create
        def _safe_response_create(*args, **kwargs):
            if cleanup_started:
                logger.debug("[Cleanup] Blocking response creation - cleanup in progress")
                return
            return original_response_create(*args, **kwargs)
        original_session.response.create = _safe_response_create

    # Attach retry handler to OpenAI realtime logger to recover from transient response failures.
    # Fix #26: Class now accepts is_cleanup callable so emit() can check cleanup state.
    # Fix #10: _retry_once checks is_cleanup() before calling response.create() to avoid
    #          firing retries after the session has been torn down.
    # Fix #9:  use get_running_loop() instead of deprecated get_event_loop().
    try:
        session = realtime_model.sessions[0]

        class _OpenAIResponseRetryHandler(logging.Handler):
            def __init__(self, session, loop, is_cleanup):
                super().__init__()
                self.session = session
                self.loop = loop
                self.is_cleanup = is_cleanup  # callable → bool
                self.last_attempt = 0.0
                self.attempts = 0
                from os import getenv
                try:
                    self.max_attempts = int(getenv('OPENAI_RETRY_MAX_ATTEMPTS', '3'))
                except Exception:
                    self.max_attempts = 3
                try:
                    self.reset_window = float(getenv('OPENAI_RETRY_RESET_WINDOW_SEC', '30'))
                except Exception:
                    self.reset_window = 30.0
                try:
                    self.delay_sec = float(getenv('OPENAI_RETRY_DELAY_SEC', '1.5'))
                except Exception:
                    self.delay_sec = 1.5

            def emit(self, record):
                # Fix #10: skip retry scheduling if cleanup is already underway
                if self.is_cleanup():
                    return
                msg = self.format(record)
                if 'response generation failed' in msg.lower():
                    now = time.time()
                    if (now - self.last_attempt) > self.reset_window:
                        self.attempts = 0
                    if self.attempts >= self.max_attempts:
                        logger.error("[Retry] Max retry attempts reached for OpenAI response failures.")
                        return
                    self.attempts += 1
                    self.last_attempt = now
                    logger.info(f"[Retry] Scheduling OpenAI response retry #{self.attempts} in {self.delay_sec:.1f}s")

                    async def _retry_once():
                        try:
                            await asyncio.sleep(self.delay_sec)
                            # Fix #10: re-check after sleep — cleanup may have started during the wait
                            if self.is_cleanup():
                                logger.debug("[Retry] Cleanup started during retry wait — aborting retry")
                                return
                            self.session.response.create()
                            logger.info("[Retry] Issued session.response.create() after failure")
                        except Exception as e:
                            logger.error(f"[Retry] Failed to issue response retry: {e}")

                    try:
                        self.loop.create_task(_retry_once())
                    except Exception as e:
                        logger.error(f"[Retry] Failed to schedule retry task: {e}")

        # Fix #9: get_running_loop() is the correct call inside an async function
        retry_handler = _OpenAIResponseRetryHandler(
            session=session,
            loop=asyncio.get_running_loop(),
            is_cleanup=lambda: cleanup_started,
        )
        retry_handler.setLevel(logging.ERROR)
        logging.getLogger('livekit.plugins.openai.realtime').addHandler(retry_handler)
        logger.info("[Retry] OpenAI realtime retry handler attached")
    except Exception as e:
        logger.error(f"[Retry] Failed to attach OpenAI retry handler: {e}")
    
    # Also start a background monitor for completion and cleanup
    async def monitor_completion():
        """Monitor for interview completion and trigger cleanup"""
        try:
            await asyncio.sleep(5)  # Initial delay
            
            # Send initial state
            if len(questions) > 0 and not questions_asked:
                # Agent should ask first question automatically
                logger.info("[QuestionTracker] Waiting for agent to ask first question...")
            
            # Monitor for completion
            timeout = 60 * 30  # 30 minutes max
            # Fix #9: use get_running_loop() — get_event_loop() deprecated in 3.10+
            loop_ref = asyncio.get_running_loop()
            start_time = loop_ref.time()

            def _total_q() -> int:
                """Fix #5: include dynamically-added questions in the completion ceiling."""
                return len(questions) + len(orchestrator.get_dynamic_questions())

            # Snapshot branch-skipped set once per loop iteration so both
            # the while-condition and the inner early-exit check use the same
            # consistent value.  Multiple calls to get_questions_to_skip() in
            # the same iteration could return different values if a branching
            # rule fires between them, which would make the two conditions
            # disagree and could cause a premature or missed exit.
            _branch_skip_snapshot: set = orchestrator.get_questions_to_skip()

            while len(questions_completed | questions_answered_by_user | _branch_skip_snapshot) < _total_q():
                # Refresh snapshot at the top of each new iteration
                _branch_skip_snapshot = orchestrator.get_questions_to_skip()

                # Check if cleanup has started
                if cleanup_started:
                    logger.info("[QuestionTracker] Cleanup started, exiting monitor")
                    break

                # Check for shutdown request from signal handler
                if shutdown_requested:
                    logger.info("[QuestionTracker] Shutdown requested, triggering cleanup")
                    await cleanup_agent_and_connections()
                    break

                await asyncio.sleep(5)

                if loop_ref.time() - start_time > timeout:
                    logger.warning("[QuestionTracker] Interview timeout reached")
                    for q_num in questions_asked:
                        if q_num not in questions_completed:
                            logger.info(f"[QuestionTracker] Question {q_num} completed (timeout)")
                            await tracker.mark_question_completed(q_num)
                            questions_completed.add(q_num)
                    await cleanup_agent_and_connections()
                    break

                # Fix #5: check against dynamic total, not static len(questions)
                # Reuse the snapshot refreshed at the top of this iteration.
                if len(questions_asked | questions_answered_by_user | _branch_skip_snapshot) >= _total_q():
                    # Give time for final answer
                    await asyncio.sleep(10)
                    
                    # Mark ALL remaining asked questions as complete
                    for q_num in questions_asked:
                        if q_num not in questions_completed:
                            logger.info(f"[QuestionTracker] Question {q_num} completed (interview ending)")
                            await tracker.mark_question_completed(q_num)
                            questions_completed.add(q_num)
                    
                    # Send completion event to frontend
                    await tracker.send_tracking_event({
                        "type": "interview_completed",
                        "participantId": tracker.anonymous_id,
                        "timestamp": datetime.now().isoformat(),
                        "totalQuestions": len(questions),
                        "questionsCompleted": len(questions_completed)
                    })
                    
                    logger.info("[QuestionTracker] Interview complete - agent will deliver closing message")
                    # DO NOT close the OpenAI connection here!
                    # The agent needs to deliver the closing message to the participant
                    # Connection will be closed when participant disconnects
                    
                    logger.info("[QuestionTracker] Waiting for user to disconnect after hearing closing message")
                    break
            
            # Final sync
            await tracker.sync_state()
            logger.info(f"[QuestionTracker] Interview complete. Questions asked: {sorted(questions_asked)}, Completed: {sorted(questions_completed)}")
            
        except asyncio.CancelledError:
            logger.info("[QuestionTracker] Monitor task cancelled")
            # Cleanup will be handled by participant_disconnected or shutdown
            raise
        except Exception as e:
            logger.error(f"[QuestionTracker] Error in completion monitor: {e}")
            # Only cleanup on unexpected errors, not on normal completion
            await cleanup_agent_and_connections()
    
    # Start completion monitor and track it
    monitor_task = asyncio.create_task(monitor_completion())
    background_tasks.append(monitor_task)
    
    # Send initial state sync and track it
    sync_task = asyncio.create_task(tracker.sync_state())
    background_tasks.append(sync_task)

    # Initialize the conversation
    try:
        session = realtime_model.sessions[0]
        session.conversation.item.create(
            llm.ChatMessage(
                role="assistant",
                content="Please begin the interaction with the user in a manner consistent with your instructions.",
            ))
        session.response.create()
    except Exception as e:
        logger.error(f"[Init] Failed to initialize conversation: {e}")
        await cleanup_agent_and_connections()
        raise



if __name__ == "__main__":
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            job_memory_warn_mb=2000,  # Warn at 2GB instead of 300MB (8GB system)
            job_memory_limit_mb=4000,  # Hard limit at 4GB
        )
    )
