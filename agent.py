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

from livekit import rtc
from livekit.agents import JobContext, WorkerOptions, cli, stt, transcription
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

from typing import Annotated, Optional
import asyncio

load_dotenv(dotenv_path=".env.local")
logger = logging.getLogger("convo-agent-worker")
logger.setLevel(logging.INFO)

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
        
    async def mark_question_started(self, question_num: int):
        """Send event when a question starts"""
        async with self._state_lock:
            self.current_question = question_num
            self.question_states[question_num] = "in_progress"
        
        await self.send_tracking_event({
            "type": "question_started",
            "questionNumber": question_num,
            "participantId": self.anonymous_id,  # Use anonymized ID for privacy
            "timestamp": datetime.now().isoformat(),
            "totalQuestions": self.total_questions
        })
        logger.info(f"[QuestionTracker] Question {question_num} started")
        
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
        await self.send_tracking_event({
            "type": "heartbeat",
            "participantId": self.participant_id,
            "timestamp": datetime.now().isoformat(),
            "questionStates": self.question_states
        })
        
    async def sync_state(self):
        """Send current state for synchronization"""
        await self.send_tracking_event({
            "type": "state_sync",
            "participantId": self.participant_id,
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
            # Ensure cleanup happens at entrypoint level too
            if not entrypoint_cleanup_done:
                logger.info("[Entrypoint] Ensuring final cleanup")
                entrypoint_cleanup_done = True

    logger.info("agent started")


async def run_multimodal_agent(ctx: JobContext, participant: rtc.RemoteParticipant, egress_start_ms: int):
    ### participant.identity is the id of the studies_participant_responses table
    participant_id = participant.identity
    
    logger.info("starting multimodal agent for " + participant_id)
    
    # Use async version with cached translations to avoid runtime translation cost
    study, questions, agent, participant_language = await fetch_study_and_questions_with_translations_async(participant_id)
    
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
            if is_translated:
                # Define distant language pairs that need extra threshold adjustments
                distant_languages = {'hi', 'ar', 'zh', 'ja', 'ko', 'th', 'he', 'fa', 'ur', 'bn', 'ta', 'te'}
                # Very distant languages that need extreme relaxation
                very_distant_languages = {'yue', 'zh', 'ja', 'ar'}  # Cantonese, Chinese, Japanese, Arabic
                
                # Check language distance
                is_very_distant = (study_lang in very_distant_languages or participant_lang in very_distant_languages)
                is_distant = (study_lang in distant_languages or participant_lang in distant_languages)
                
                if 'yue' in [study_lang, participant_lang]:
                    # Cantonese needs the most extreme relaxation due to semantic differences
                    os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.30'  # Very low threshold
                    os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.28'  
                    os.environ['OPENAI_GAP_DELTA'] = '0.0'  # No gap check - questions score too similarly
                    os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.0'  # No gap check
                    logger.info(f"[MatcherInit] Cantonese translation detected ({study_lang}→{participant_lang}): Using very relaxed thresholds (similarity: 0.30/0.28, gap: disabled)")
                elif is_very_distant:
                    # For very distant languages (Chinese, Japanese, Arabic)
                    os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.35'  # Reduced from 0.40
                    os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.33'  # Reduced from 0.38
                    os.environ['OPENAI_GAP_DELTA'] = '0.025'  # Reduced from 0.03
                    os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.015'  # Reduced from 0.02
                    logger.info(f"[MatcherInit] Very distant language translation ({study_lang}→{participant_lang}): Using very relaxed thresholds (similarity: 0.35/0.33, gap: 0.025/0.015)")
                elif is_distant:
                    # For distant language translations (e.g., Hindi↔English), use much more relaxed thresholds
                    os.environ['OPENAI_SIMILARITY_THRESHOLD'] = '0.40'  # Reduced from 0.50
                    os.environ['OPENAI_SIMILARITY_THRESHOLD_NON_EN'] = '0.38'  # Reduced from 0.46
                    os.environ['OPENAI_GAP_DELTA'] = '0.03'  # Reduced from 0.08
                    os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.02'  # Reduced from 0.05
                    logger.info(f"[MatcherInit] Distant language translation detected ({study_lang}→{participant_lang}): Using relaxed thresholds (similarity: 0.40/0.38, gap: 0.03/0.02)")
                else:
                    # For closer language translations (e.g., French↔English), use moderately relaxed gap
                    os.environ['OPENAI_GAP_DELTA'] = '0.04'  # Reduced from 0.08
                    os.environ['OPENAI_GAP_DELTA_NON_EN'] = '0.03'  # Reduced from 0.05
                    logger.info(f"[MatcherInit] Translation detected ({study_lang}→{participant_lang}): Using relaxed gap deltas (0.04 for EN, 0.03 for non-EN)")
            
            # Initialize the matcher with timeout protection and timing
            # In production, this can take too long and cause timeouts
            try:
                # Set timeout based on environment (longer for local development)
                timeout_seconds = float(os.getenv('MATCHER_INIT_TIMEOUT', '15.0'))
                logger.info(f"[MatcherInit] Initializing matcher with {timeout_seconds}s timeout")
                import time as _t
                t_matcher_start = _t.time()
                # Attempt to fetch/create cached embeddings for these questions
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
                        participant_lang,  # Both are now in participant's language after translation
                        precomputed_embeddings=precomputed,
                    ),
                    timeout=timeout_seconds,
                )
                elapsed = time.time() - start_time
                logger.info(f"[MatcherInit] Matcher initialization completed in {elapsed:.2f} seconds (matcher call {(_t.time()-t_matcher_start):.2f}s)")
                return matcher
                
            except asyncio.TimeoutError:
                elapsed = time.time() - start_time
                logger.warning(f"[MatcherInit] Matcher initialization timed out after {elapsed:.2f} seconds")
                logger.warning("[MatcherInit] Agent will continue with fallback keyword detection only")
                # Return None to indicate matcher is not available
                # The agent will fall back to keyword-based detection
                return None
            
        except Exception as e:
            logger.error(f"[MatcherInit] Failed to initialize matcher: {e}", exc_info=True)
            matcher_init_error = e
            raise
    
    # Track state for question monitoring
    current_question = None
    questions_asked = set()
    questions_completed = set()
    last_agent_speech = ""
    # Track per-expected-index acceptance smoothing for non-English
    expected_max_scores = {}
    expected_attempts = {}
    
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
                # Wait for matcher to be ready with timeout
                matcher_ready = False
                if matcher_future is not None:
                    try:
                        # Wait up to 5 seconds for matcher to be ready
                        logger.info("[QuestionTracker] Waiting for matcher initialization...")
                        await asyncio.wait_for(matcher_future, timeout=5.0)
                        matcher_ready = (matcher is not None)
                        if matcher_ready:
                            logger.info("[QuestionTracker] Matcher is ready")
                    except asyncio.TimeoutError:
                        logger.warning("[QuestionTracker] Matcher initialization timeout - using fallback")
                    except Exception as e:
                        logger.error(f"[QuestionTracker] Matcher initialization failed: {e}")
                else:
                    # Matcher hasn't even started initializing yet
                    logger.info("[QuestionTracker] Matcher not yet initialized - using fallback")
                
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
                    
                    # Process detected question from fallback
                    if detected_question:
                        if detected_question not in questions_asked:
                            logger.info(f"[QuestionTracker] Question {detected_question} started (fallback)")
                            asyncio.create_task(tracker.mark_question_started(detected_question))
                            questions_asked.add(detected_question)
                            
                            # Mark previous question as complete if transitioning
                            if current_question and current_question != detected_question and current_question not in questions_completed:
                                if current_question in questions_asked:
                                    logger.info(f"[QuestionTracker] Question {current_question} completed (transition)")
                                    asyncio.create_task(tracker.mark_question_completed(current_question))
                                    questions_completed.add(current_question)
                            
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

                # Use the standard matcher method that works with both old and new implementations
                try:
                    # Check if matcher has async method (universal) or sync method (enhanced)
                    if hasattr(matcher, 'find_question_in_speech_async'):
                        logger.info("[QuestionTracker] Using async matcher method")
                        detected_question = await matcher.find_question_in_speech_async(agent_text)
                    else:
                        logger.info("[QuestionTracker] Using sync matcher method via thread")
                        detected_question = await asyncio.to_thread(
                            matcher.find_question_in_speech, agent_text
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
                    # New main question detected
                    if detected_question not in questions_asked:
                        logger.info(f"[QuestionTracker] Question {detected_question} started (semantic match)")
                        asyncio.create_task(tracker.mark_question_started(detected_question))
                        questions_asked.add(detected_question)

                        # Mark previous question as complete if transitioning
                        if current_question and current_question != detected_question and current_question not in questions_completed:
                            # Only mark complete if it was actually asked
                            if current_question in questions_asked:
                                logger.info(f"[QuestionTracker] Question {current_question} completed (transition)")
                                asyncio.create_task(tracker.mark_question_completed(current_question))
                                questions_completed.add(current_question)
                            else:
                                logger.warning(f"[QuestionTracker] Skipping completion for Q{current_question} - was never asked")

                        current_question = detected_question

                elif is_follow_up and current_question:
                    logger.debug(f"[QuestionTracker] Follow-up for question {current_question}")
                    
            except Exception as e:
                logger.error(f"[QuestionTracker] Error in speech processing: {e}", exc_info=True)

        # Schedule heavy processing in the background to avoid event loop blocking
        logger.info("[QuestionTracker] Creating async task for speech processing")
        try:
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
    async def cleanup_agent_and_connections():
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
                
                # Step 2: Remove event handlers
                if multimodal_agent:
                    try:
                        logger.info("[Cleanup] Removing agent event handlers")
                        multimodal_agent.off("agent_speech_committed", on_agent_speech_committed)
                        multimodal_agent.off("agent_speech_interrupted", on_agent_speech_interrupted)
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
    
    # Register event handlers
    logger.info("[QuestionTracker] Registering speech event handlers")
    multimodal_agent.on("agent_speech_committed", on_agent_speech_committed)
    multimodal_agent.on("agent_speech_interrupted", on_agent_speech_interrupted)
    logger.info(f"[QuestionTracker] Handlers registered for multimodal_agent: {type(multimodal_agent).__name__}")
    
    # Start the agent IMMEDIATELY to avoid timeout
    logger.info("[QuestionTracker] Starting multimodal agent (before matcher init)")
    agent_start_time = time.time()
    multimodal_agent.start(ctx.room, participant)
    logger.info(f"[QuestionTracker] Agent started in {time.time() - agent_start_time:.2f} seconds")
    
    # NOW start the matcher initialization in the background AFTER agent has started
    logger.info("[QuestionTracker] Starting background matcher initialization")
    matcher_future = asyncio.create_task(initialize_matcher_async())
    background_tasks.append(matcher_future)
    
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

    # Attach retry handler to OpenAI realtime logger to recover from transient response failures
    try:
        session = realtime_model.sessions[0]
        class _OpenAIResponseRetryHandler(logging.Handler):
            def __init__(self, session, loop):
                super().__init__()
                self.session = session
                self.loop = loop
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
                            self.session.response.create()
                            logger.info("[Retry] Issued session.response.create() after failure")
                        except Exception as e:
                            logger.error(f"[Retry] Failed to issue response retry: {e}")
                    try:
                        self.loop.create_task(_retry_once())
                    except Exception as e:
                        logger.error(f"[Retry] Failed to schedule retry task: {e}")

        retry_handler = _OpenAIResponseRetryHandler(session=session, loop=asyncio.get_event_loop())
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
            start_time = asyncio.get_event_loop().time()
            
            while len(questions_completed) < len(questions):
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
                
                if asyncio.get_event_loop().time() - start_time > timeout:
                    logger.warning("[QuestionTracker] Interview timeout reached")
                    # Mark any remaining asked questions as complete before timing out
                    for q_num in questions_asked:
                        if q_num not in questions_completed:
                            logger.info(f"[QuestionTracker] Question {q_num} completed (timeout)")
                            await tracker.mark_question_completed(q_num)
                            questions_completed.add(q_num)
                    # Trigger cleanup on timeout
                    await cleanup_agent_and_connections()
                    break
                    
                # Check if all questions have been asked
                if len(questions_asked) == len(questions):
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
