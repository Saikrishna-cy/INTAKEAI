from __future__ import annotations
# Force unbuffered output BEFORE any imports so subprocess logs appear in the
# terminal immediately. Python buffers stdout in spawned subprocesses by default,
# making the terminal look silent even though logs are being written.
import os as _os
_os.environ.setdefault("PYTHONUNBUFFERED", "1")
import sys as _sys
for _f in (_sys.stdout, _sys.stderr):
    try:
        _f.reconfigure(line_buffering=True)
    except Exception:
        pass

import time
import os
import logging
import asyncio
import inspect
import sys
import json
import atexit
import signal
import threading
import concurrent.futures
import re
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
import openai as _openai_sdk  # native openai package (livekit.plugins.openai shadows 'openai' above)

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
from convo_backend.agent_runtime.agent.flow_state import (
    ConversationPhase,
    ConversationStateMachine,
    OwnedTaskRegistry,
    compute_agent_detection_exclusions,
    looks_like_follow_up_prompt,
)
from convo_backend.agent_runtime.agent.smart_skip import (
    adaptive_smart_skip_threshold,
    filter_embedding_skip_candidates,
    fuse_smart_skip_signals,
)
from convo_backend.collect.translation.question_translator import get_translator
# NOTE: Do not import heavy matchers at module import time to reduce parent process memory.
from convo_backend.agent_runtime.security.security_utils import validate_participant_id, anonymize_participant_id, sanitize_for_logging
from convo_backend.storage.caching.embeddings_cache import get_or_create_question_embeddings
from convo_backend.analyze.engines import (
    InterviewOrchestrator,
    InterviewContext,
    SentimentEngine,
    BranchingEngine,
    InterviewMemoryEngine,
)
from convo_backend.storage.supabase.sentiment_storage import persist_sentiment_report, persist_to_analysis_tables

from typing import Annotated, Optional
import asyncio

load_dotenv(dotenv_path=".env")                          # base config (.env)
load_dotenv(dotenv_path=".env.local", override=True)     # local overrides if file exists
_LOG_FILE = "/tmp/convo-agent.log"
_log_fmt = "%(asctime)s - %(levelname)-4s %(name)s - %(message)s"
import sys as _sys_log
# Flush stdout immediately — Python buffers subprocess output by default which
# makes the terminal look silent. Open a new unbuffered wrapper around fd 1.
try:
    _sys_log.stdout = open(_sys_log.stdout.fileno(), mode='w', buffering=1, closefd=False)
    _sys_log.stderr = open(_sys_log.stderr.fileno(), mode='w', buffering=1, closefd=False)
except Exception:
    pass
_stream_handler = logging.StreamHandler(_sys_log.stdout)
_stream_handler.setFormatter(logging.Formatter(_log_fmt))
_root_logger = logging.getLogger()
if not _root_logger.handlers:
    # Local/dev startup path (no LogQueueHandler pre-installed by LiveKit).
    # StreamHandler only — FileHandler is added in entrypoint() for the job
    # subprocess only.  Adding FileHandler here would cause 2-4x duplication:
    # the LiveKit worker architecture spawns multiple processes (main, watcher,
    # job) each of which runs this module-level code, and the parent processes
    # also receive child logs via IPC and re-emit them through their handlers.
    logging.basicConfig(
        level=logging.INFO,
        format=_log_fmt,
        handlers=[_stream_handler],
    )
else:
    # Worker/LiveKit path: LogQueueHandler already installed by LiveKit IPC.
    _root_logger.setLevel(logging.INFO)

# Terminal/backend visibility fail-safe: ensure at least one StreamHandler is
# always present on root logger so local runs never appear "silent".
if not any(isinstance(h, logging.StreamHandler) for h in _root_logger.handlers):
    _root_logger.addHandler(_stream_handler)
logger = logging.getLogger("convo-agent-worker")
logger.setLevel(logging.INFO)
logger.propagate = True

# Thread-safe in-process guard against duplicate entrypoint() calls for the
# same room (handles both asyncio coroutine and thread executor modes).
# flock handles cross-process duplicates but NOT same-process re-locks on macOS.
import threading as _threading
_active_rooms_lock = _threading.Lock()
_active_rooms: set = set()
_active_interviews_lock = _threading.Lock()
_active_interviews: set = set()

class _BurstDuplicateFilter(logging.Filter):
    """Drop identical log records emitted in a tight burst window."""

    def __init__(self, window_sec: float = 0.20):
        super().__init__()
        self.window_sec = window_sec
        self._last_seen: dict[tuple[str, int, str], float] = {}

    def filter(self, record: logging.LogRecord) -> bool:
        now = time.monotonic()
        msg = record.getMessage()
        # Canonicalize trailing structured context emitted by some runtimes,
        # e.g. `... {"pid": 123, "job_id": "..."}` so plain and structured
        # variants dedupe as one burst event.
        msg = re.sub(
            r"\s+\{[^{}]*\"(?:pid|job_id|dispatch_id)\"[^{}]*\}\s*$",
            "",
            msg,
        )
        key = (record.name, record.levelno, msg)
        last = self._last_seen.get(key)
        self._last_seen[key] = now
        if last is None:
            return True
        return (now - last) > self.window_sec


class _OpenAIRealtimeInvalidStateFilter(logging.Filter):
    """Suppress known non-fatal LiveKit/OpenAI cancellation race spam."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name != "livekit.plugins.openai.realtime":
            return True
        msg = record.getMessage()
        if "response_cancel_not_active" in msg:
            return False
        if "conversation_already_has_active_response" in msg:
            return False
        if "failed to handle OpenAI S2S message" not in msg:
            return True
        if not record.exc_info:
            return True
        _exc_type, _exc_val, _exc_tb = record.exc_info
        return not isinstance(_exc_val, asyncio.InvalidStateError)


_root_logger.addFilter(_BurstDuplicateFilter())
logging.getLogger("livekit.plugins.openai.realtime").addFilter(_OpenAIRealtimeInvalidStateFilter())

# Suppress verbose debug loggers that flood the output and bury application logs.
for _noisy_logger in (
    "hpack", "httpcore", "httpcore.http2", "httpx",
    "livekit.plugins.openai.realtime",  # S2S WebSocket frame-level noise
    "livekit",                          # Rust bridge debug events
    "openai._base_client",              # per-request HTTP debug lines
    "asyncio",                          # selector debug spam (KqueueSelector, etc.)
):
    logging.getLogger(_noisy_logger).setLevel(logging.WARNING)

# Keep LiveKit agent lifecycle lines visible in terminal/backend for operability.
logging.getLogger("livekit.agents").setLevel(logging.INFO)

# Shared AsyncOpenAI client — created once at module level and reused across
# all skip-detection calls. Creating a new client per call leaks the underlying
# httpx.AsyncClient (connection pool + file descriptors) because the caller
# never closes the short-lived instance. One shared client avoids this entirely.
# Default matcher thresholds — read once at module load so the per-utterance
# hot path avoids repeated getenv/float conversion on every speech event.
# initialize_matcher_async may override these in os.environ for a given interview
# (language-pair-specific tuning), so the hot path still reads from os.environ
# but falls back to these if the key is missing or malformed.
_TH_EN_DEFAULT: float = float(os.getenv('QUESTION_MATCHER_THRESHOLD', '0.58'))
_TH_NON_EN_DEFAULT: float = float(os.getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', '0.52'))
_SMART_SKIP_THRESHOLD_DEFAULT: float = float(os.getenv('SMART_SKIP_THRESHOLD', '0.45'))
_SMART_SKIP_ENGINE_WAIT_SEC_DEFAULT: float = float(os.getenv("SMART_SKIP_ENGINE_WAIT_SEC", "0.25"))
_SMART_SKIP_ENABLED_DEFAULT: bool = os.getenv("SMART_SKIP_ENABLED", "true").strip().lower() in {"1", "true", "yes", "on"}
_AUTO_DISCONNECT_ON_COMPLETE_DEFAULT: bool = os.getenv("AUTO_DISCONNECT_ON_COMPLETE", "true").strip().lower() in {"1", "true", "yes", "on"}
try:
    _AUTO_DISCONNECT_DELAY_SEC_DEFAULT: float = max(
        1.0, min(12.0, float(os.getenv("AUTO_DISCONNECT_DELAY_SEC", "2.5")))
    )
except ValueError:
    _AUTO_DISCONNECT_DELAY_SEC_DEFAULT = 2.5
try:
    _USER_SPEECH_MIN_CHARS_DEFAULT: int = max(1, int(os.getenv("USER_SPEECH_MIN_CHARS", "2")))
except ValueError:
    _USER_SPEECH_MIN_CHARS_DEFAULT = 3
try:
    _ANSWER_COMPLETENESS_MIN_DEFAULT: float = max(
        0.0, min(1.0, float(os.getenv("ANSWER_COMPLETENESS_MIN", "0.20")))
    )
except ValueError:
    _ANSWER_COMPLETENESS_MIN_DEFAULT = 0.20
try:
    _ANSWER_MIN_WORDS_DEFAULT: int = max(1, min(50, int(os.getenv("ANSWER_MIN_WORDS", "6"))))
except ValueError:
    _ANSWER_MIN_WORDS_DEFAULT = 6
try:
    _NEXT_QUESTION_NUDGE_SEC_DEFAULT: float = max(
        0.5, min(6.0, float(os.getenv("NEXT_QUESTION_NUDGE_SEC", "1.8")))
    )
except ValueError:
    _NEXT_QUESTION_NUDGE_SEC_DEFAULT = 1.8
try:
    _POST_ANSWER_MIN_SILENCE_SEC_DEFAULT: float = max(
        1.0, min(12.0, float(os.getenv("POST_ANSWER_MIN_SILENCE_SEC", "4.0")))
    )
except ValueError:
    _POST_ANSWER_MIN_SILENCE_SEC_DEFAULT = 4.0
try:
    _FOLLOWUP_RESPONSE_GRACE_SEC_DEFAULT: float = max(
        2.0, min(20.0, float(os.getenv("FOLLOWUP_RESPONSE_GRACE_SEC", "10.0")))
    )
except ValueError:
    _FOLLOWUP_RESPONSE_GRACE_SEC_DEFAULT = 10.0

_SHARED_OPENAI_CLIENT: "_openai_sdk.AsyncOpenAI | None" = None

def _get_shared_openai_client() -> "_openai_sdk.AsyncOpenAI | None":
    global _SHARED_OPENAI_CLIENT
    if _SHARED_OPENAI_CLIENT is None:
        _api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if _api_key:
            _SHARED_OPENAI_CLIENT = _openai_sdk.AsyncOpenAI(api_key=_api_key)
    return _SHARED_OPENAI_CLIENT

# --- LLM-powered smart skip detection ----------------------------

async def _llm_detect_answered_questions(
    user_text: str,
    upcoming: list,   # list of (q_index: int, q_text: str)
    client,           # openai.AsyncOpenAI instance
) -> list:
    """Use GPT-4o-mini to identify which upcoming questions the participant already answered."""
    # Allow local/dev runs to disable Smart Skip LLM calls entirely to avoid
    # mid-interview stalls when no key/network is available.
    use_llm = os.getenv("SMART_SKIP_USE_LLM", "true").strip().lower() in {"1", "true", "yes", "on"}
    if not use_llm:
        return []

    if not upcoming or not client:
        return []
    q_lines = "\n".join(f"Q{idx}: {text}" for idx, text in upcoming)

    timeout_raw = os.getenv("SMART_SKIP_LLM_TIMEOUT_SEC", "2.5").strip()
    try:
        llm_timeout_sec = max(0.5, min(10.0, float(timeout_raw)))
    except ValueError:
        llm_timeout_sec = 2.5

    try:
        resp = await asyncio.wait_for(
            client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "You are analyzing a research interview. "
                            "The participant just gave a response to one question. "
                            "Identify which OTHER upcoming questions the participant ALREADY answered "
                            "(even indirectly or briefly). "
                            "Return ONLY valid JSON: {\"answered\": [list of question numbers]}. "
                            "Be generous: include a question if the participant mentioned ANYTHING relevant to it, "
                            "even briefly or indirectly. If the participant said they love a specific feature, "
                            "that answers 'what feature do you like most?'. "
                            "If they mentioned a colour, that answers 'what is your favourite colour?'. "
                            "Only exclude a question if the participant said absolutely nothing related to it."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Participant's response:\n\"{user_text}\"\n\n"
                            f"Upcoming questions:\n{q_lines}\n\n"
                            "Which question numbers (if any) did the participant already answer? "
                            "Return JSON: {\"answered\": [numbers]}"
                        ),
                    },
                ],
                temperature=0.0,
                max_tokens=60,
                response_format={"type": "json_object"},
            ),
            timeout=llm_timeout_sec,
        )
        if not resp.choices:
            return []
        raw = resp.choices[0].message.content or ""
        if not raw.strip():
            return []
        parsed = json.loads(raw)
        logger.info(f"[SmartSkip] LLM response: answered={parsed.get('answered', [])}")
        valid_idx = {idx for idx, _ in upcoming}
        return [int(i) for i in parsed.get("answered", []) if int(i) in valid_idx]
    except asyncio.TimeoutError:
        logger.warning(
            f"[SmartSkip] LLM detection timed out after {llm_timeout_sec:.1f}s "
            f"(upcoming={len(upcoming)}). Falling back to embedding/no-skip."
        )
        return []
    except Exception as e:
        logger.warning(f"[SmartSkip] LLM detection failed: {e}")
        return []


# --- Lightweight model warmup (non-blocking for event loop) ---
_warmup_done = False
_warmup_lock = asyncio.Lock()

# Persistent thread pool that bypasses asyncio's default executor.
# asyncio.to_thread / run_in_executor(None) can fail on Python 3.14+ when the
# loop's default executor has been shut down between jobs. Using an explicit pool
# with asyncio.wrap_future() avoids that code path entirely.
_THREAD_POOL = concurrent.futures.ThreadPoolExecutor(thread_name_prefix="convo-worker")

def _shutdown_thread_pool() -> None:
    """
    Shutdown the warmup thread pool at process exit.
    Waits up to 5 seconds for any running worker (e.g. cached model load ≈ instant).
    If a worker is still running after the timeout (first-run HuggingFace download
    on cold cache), we abandon it — Python kills daemon threads at interpreter exit,
    and the brief "I/O on closed file" log noise is acceptable.
    """
    import threading as _threading
    _done = _threading.Event()

    def _do():
        try:
            _THREAD_POOL.shutdown(wait=True, cancel_futures=True)
        except Exception:
            pass
        finally:
            _done.set()

    _t = _threading.Thread(target=_do, daemon=True, name="pool-shutdown")
    _t.start()
    _done.wait(timeout=5.0)

atexit.register(_shutdown_thread_pool)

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
        # Run model load off the event loop (use explicit pool to avoid default-executor
        # shutdown issues on Python 3.14+ in subprocess job contexts)
        await asyncio.wrap_future(_THREAD_POOL.submit(_preload_sync))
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
        self.room_closed = False  # Set when room disconnects — stops retry loops immediately
        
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
        # Room already closed — skip immediately, no point retrying
        if self.room_closed:
            return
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
            if self.room_closed:
                logger.debug(f"[QuestionTracker] Room closed — dropping event: {data.get('type')}")
                return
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
    # In-process duplicate guard — MUST be the very first check, before any logging
    # normalization or connect.  On macOS, flock(LOCK_EX|LOCK_NB) allows the same OS
    # process to re-lock the same file (BSD semantics), so a second coroutine or thread
    # in the same process can pass the flock check.  This set-based guard is atomic in
    # asyncio (no await between check and add) and uses a threading.Lock for thread
    # executor safety.
    _room_name_for_guard = ctx.room.name

    # ── Guard 1: In-process (same asyncio loop or thread executor) ────────────
    with _active_rooms_lock:
        if _room_name_for_guard in _active_rooms:
            logger.warning(
                f"[Entrypoint] Room {_room_name_for_guard!r} already handled in this "
                f"process — exiting duplicate entrypoint"
            )
            return
        _active_rooms.add(_room_name_for_guard)

    # ── Guard 2: Cross-process (two OS processes dispatched for same room) ────
    # MUST run before logging normalization so a losing process exits before it
    # adds a FileHandler and causes 2x writes to /tmp/convo-agent.log.
    # On macOS flock(LOCK_EX|LOCK_NB) may allow same-process re-lock (BSD
    # semantics) — Guard 1 above handles that case.
    import fcntl as _fcntl
    _room_lock_path = f"/tmp/convo-room-{_room_name_for_guard[-60:].replace('/', '_')}.lock"
    _room_lock_file = None
    try:
        _room_lock_file = open(_room_lock_path, "a")   # 'a' avoids truncation race
        _fcntl.flock(_room_lock_file, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
        logger.info(f"[Entrypoint] Room lock acquired: {_room_lock_path}")
    except OSError:
        logger.warning(
            f"[Entrypoint] Another process already handling room {_room_name_for_guard} "
            f"— exiting duplicate"
        )
        if _room_lock_file:
            _room_lock_file.close()
        with _active_rooms_lock:
            _active_rooms.discard(_room_name_for_guard)
        return

    _loop = asyncio.get_running_loop()
    _prev_exc_handler = _loop.get_exception_handler()
    try:
        # NOTE: Do NOT call logging.basicConfig(force=True) here.
        # livekit-agents installs a LogQueueHandler on the root logger before calling this
        # entrypoint (see livekit/agents/ipc/proc_client.py:initialize_logger). That handler
        # forwards log records over an IPC socket to the parent worker process, which writes
        # them to stdout/stderr (visible in Render.com / deployment logs).
        # force=True would strip that handler, silently dropping all job-subprocess logs.
        # In LiveKit worker subprocesses, prefer the IPC queue logger handler. Keeping
        # inherited stream/file handlers alongside LogQueueHandler causes heavy
        # duplication (2-4x each line). Queue forwarding keeps terminal/backend logs
        # visible via the parent worker process.
        _root = logging.getLogger()
        _handlers = list(getattr(_root, "handlers", []))
        _queue_handlers = [h for h in _handlers if h.__class__.__name__ == "LogQueueHandler"]
        _handler_names = [h.__class__.__name__ for h in _handlers]
        logger.info(
            f"[Logging] Worker handler inventory: total={len(_handlers)} "
            f"queue={len(_queue_handlers)} handlers={_handler_names}"
        )
        if _queue_handlers:
            # Job subprocess path: keep queue-only handlers.
            # Do not attach a local FileHandler here; queue-forwarded records are
            # already written by the parent worker logger path in this runtime.
            # Adding a second FileHandler in the job process causes 2x file lines.
            for _h in list(_handlers):
                if _h not in _queue_handlers:
                    _root.removeHandler(_h)
            # Defensive hard-reset: some runtimes may re-attach a StreamHandler
            # during startup races. Force root to queue handlers only.
            _root.handlers = [h for h in _root.handlers if h.__class__.__name__ == "LogQueueHandler"]
            # Also strip any direct handlers on child loggers; in queue mode we want
            # a single route (logger -> root LogQueueHandler -> parent process).
            for _lg in list(logging.root.manager.loggerDict.values()):
                if not isinstance(_lg, logging.Logger):
                    continue
                for _h in list(getattr(_lg, "handlers", [])):
                    if _h.__class__.__name__ != "LogQueueHandler":
                        _lg.removeHandler(_h)
                _lg.propagate = True
            # Disk fallback: attach a FileHandler so logs are always on disk even
            # when the IPC queue path is the primary route.  Using a job-specific
            # path avoids double-writing the parent's convo-agent.log file.
            _job_log_file = "/tmp/convo-agent-job.log"
            try:
                _file_handler = logging.FileHandler(_job_log_file, mode="a", encoding="utf-8")
                _file_handler.setFormatter(logging.Formatter(_log_fmt))
                _root.handlers.append(_file_handler)
            except Exception as _fh_err:
                pass  # non-fatal — IPC queue is still the primary route

            # Guardrail: once queue mode is active, block future non-queue/non-file
            # handler attachment attempts that would re-introduce duplicate log lines.
            if not hasattr(_root, "_convo_orig_add_handler"):
                _root._convo_orig_add_handler = _root.addHandler

                def _queue_only_add_handler(_handler):
                    if _handler.__class__.__name__ not in ("LogQueueHandler", "FileHandler"):
                        return
                    return _root._convo_orig_add_handler(_handler)

                _root.addHandler = _queue_only_add_handler
            logger.info(
                f"[Logging] Normalized to queue-only handlers: kept={len(_queue_handlers)} "
                f"removed={len(_handlers) - len(_queue_handlers)} log_file={_LOG_FILE}"
            )
        else:
            _has_stream = any(isinstance(h, logging.StreamHandler) for h in _handlers)
            if not _has_stream:
                _fallback_stream = logging.StreamHandler(_sys_log.stdout)
                _fallback_stream.setFormatter(logging.Formatter(_log_fmt))
                _root.addHandler(_fallback_stream)
                logger.info("[Logging] Added fallback StreamHandler for local visibility")

        # Suppress benign "Future exception was never retrieved" noise for
        # expected channel-closure conditions during shutdown.
        def _filtered_loop_exception_handler(loop, context):
            _exc = context.get("exception")
            _msg = context.get("message", "")
            if isinstance(_exc, ChanClosed):
                logger.debug("[Loop] Suppressed benign ChanClosed exception")
                return
            if "ChanClosed" in str(_msg):
                logger.debug("[Loop] Suppressed benign ChanClosed loop message")
                return
            if _prev_exc_handler is not None:
                _prev_exc_handler(loop, context)
            else:
                loop.default_exception_handler(context)

        _loop.set_exception_handler(_filtered_loop_exception_handler)

        logger.info(f"connecting to room {ctx.room.name}")
        # Ensure heavy models are preloaded without blocking LiveKit's event loop
        await warmup_models()
        await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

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
        # Always restore loop exception handler and release room ownership
        # only after the interview lifecycle has actually finished.
        _loop.set_exception_handler(_prev_exc_handler)
        with _active_rooms_lock:
            _active_rooms.discard(_room_name_for_guard)
        if _room_lock_file:
            try:
                import fcntl as _fcntl
                _fcntl.flock(_room_lock_file, _fcntl.LOCK_UN)
                _room_lock_file.close()
                if os.path.exists(_room_lock_path):
                    os.remove(_room_lock_path)
            except Exception:
                pass


async def run_multimodal_agent(ctx: JobContext, participant: rtc.RemoteParticipant, egress_start_ms: int):
    ### participant.identity is the id of the studies_participant_responses table
    participant_id = participant.identity
    _interview_key = f"{ctx.room.name}::{participant_id}"
    with _active_interviews_lock:
        if _interview_key in _active_interviews:
            logger.warning(
                f"[Entrypoint] Duplicate interview pipeline blocked for participant={participant_id} "
                f"room={ctx.room.name}"
            )
            return
        _active_interviews.add(_interview_key)
    
    logger.info("starting multimodal agent for " + participant_id)
    
    # Use async version with cached translations to avoid runtime translation cost
    try:
        study, questions, agent, participant_language = await fetch_study_and_questions_with_translations_async(participant_id)
    except Exception as _fetch_exc:
        logger.error(f"[Startup] Failed to fetch study data for participant {participant_id}: {_fetch_exc}")
        try:
            await ctx.room.disconnect()
        except Exception as _disc_exc:
            logger.warning(f"[Startup] Failed to disconnect room after fetch error: {_disc_exc}")
        with _active_interviews_lock:
            _active_interviews.discard(_interview_key)
        return
    
    # Validate that we got usable data before proceeding
    if not study or not questions:
        logger.error(
            f"[Startup] Missing study or questions for participant {participant_id} "
            f"(study={study}, questions_count={len(questions) if questions else None}) — aborting"
        )
        try:
            await ctx.room.disconnect()
        except Exception as _disc_exc:
            logger.warning(f"[Startup] Failed to disconnect room after missing data: {_disc_exc}")
        with _active_interviews_lock:
            _active_interviews.discard(_interview_key)
        return

    # Log concise summaries to avoid heavy log overhead on shared CPU
    try:
        logger.info(f"Study: id={study.get('id')} language={study.get('language')}")
        logger.info(f"Questions loaded: count={len(questions)}")
    except Exception:
        logger.info("Study and questions loaded")

    # Map question_index (1-indexed) → studies_questions UUID for sentiment persistence
    question_id_map = {
        (i + 1): q.get('id')
        for i, q in enumerate(questions)
        if isinstance(q, dict) and q.get('id')
    }
    
    # Cleanup tracking variables
    cleanup_done = False
    cleanup_started = False  # Track if cleanup has started
    cleanup_reason = "not_set"
    cleanup_lock = asyncio.Lock()
    background_tasks = []  # Backward-compatible snapshot for logs/debugging
    owned_tasks = OwnedTaskRegistry()
    multimodal_agent = None  # Will store the agent instance
    realtime_model = None  # Will store the model instance
    retry_handler = None  # Will store the retry handler
    
    # Flag to trigger cleanup from signal handler
    shutdown_requested = False
    
    # Get the current event loop for the signal handler
    loop = asyncio.get_running_loop()
    
    # Create question tracker for real-time progress tracking
    tracker = QuestionTracker(ctx, participant_id, len(questions))
    flow_state = ConversationStateMachine()

    def _track_task(task: asyncio.Task | None) -> asyncio.Task | None:
        if task is None:
            return None
        owned_tasks.track(task)
        if task not in background_tasks:
            background_tasks.append(task)
        return task

    def _prune_background_tasks() -> None:
        background_tasks[:] = [t for t in background_tasks if not t.done()]

    def _create_owned_task(coro, *, name: str) -> asyncio.Task | None:
        if cleanup_started or owned_tasks.closed:
            if inspect.iscoroutine(coro):
                coro.close()
            return None
        _prune_background_tasks()
        task = owned_tasks.create_task(coro, name=name)
        if task is not None:
            background_tasks.append(task)
        return task
    
    # Create the interview prompt
    prompt = create_interview_guide(study, questions, agent, participant_language)
    base_prompt = prompt          # stored for memory engine mid-interview instruction updates
    _memory_ctx_string = ""       # latest context block from InterviewMemoryEngine
    _branch_ctx_string = ""       # accumulated instruction block from BranchingEngine rules
    _skip_ctx_string = ""         # accumulated "do not re-ask" notices from Smart Skip
    _MAX_BRANCH_CTX_CHARS = 2000  # cap to avoid token-limit overflow
    _MAX_SKIP_CTX_CHARS = 1500    # cap for smart-skip instruction block
    # Locks for shared mutable state
    _skip_ctx_lock = asyncio.Lock()       # guards _skip_ctx_string reads/writes
    _transition_lock = asyncio.Lock()     # prevents double-completion in _handle_question_transition

    realtime_model = openai.realtime.RealtimeModel(
        turn_detection=openai.realtime.ServerVadOptions(
            threshold=0.5,
            prefix_padding_ms=300,
            silence_duration_ms=int(os.getenv("VAD_SILENCE_MS", "700"))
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

    # ── Modular Engine Integration ─────────────────────────────────────────────
    orchestrator = InterviewOrchestrator()
    orchestrator.register_engine(SentimentEngine())
    orchestrator.register_engine(BranchingEngine())
    _memory_engine = InterviewMemoryEngine()
    orchestrator.register_engine(_memory_engine)

    def _build_flow_ctx_string() -> str:
        """Hard guardrail for the active unresolved question — placed first in instructions."""
        if current_question is None or flow_state.is_terminal:
            return ""
        # Once all questions are covered, suppress the guardrail so closing
        # instructions are not contradicted by "Do NOT use closing phrases".
        if all_questions_done_event.is_set():
            return ""

        _branch_skipped_now = orchestrator.get_questions_to_skip() if orchestrator else set()
        _current_is_covered = (
            current_question in questions_with_user_response
            or current_question in questions_answered_by_user
            or current_question in _branch_skipped_now
        )
        if _current_is_covered:
            return ""

        if current_question <= len(questions):
            _q_text = questions[current_question - 1].get("question", f"Question {current_question}")
        else:
            _dq_map = {
                dq.get("_dynamic_index"): dq.get("question", "")
                for dq in (orchestrator.get_dynamic_questions() if orchestrator else [])
            }
            _q_text = _dq_map.get(current_question) or f"Question {current_question}"

        _follow_up_line = ""
        if flow_state.follow_up_parent == current_question:
            _follow_up_line = (
                "• A clarification follow-up is active. Stay on this question until the participant answers it.\n"
            )

        return (
            "\n\n## FLOW RULE — HIGHEST PRIORITY\n"
            f"Current question: Q{current_question}: \"{_q_text[:120]}\"\n"
            "The participant has NOT finished answering it.\n"
            f"{_follow_up_line}"
            "• Do NOT jump to any later question until this one is answered.\n"
            "• Do NOT use any closing phrase ('that wraps up', 'this concludes', "
            "'thank you for your time', 'that's all the questions', or any farewell).\n"
            "• Do NOT assume the interview is complete.\n"
            "• Do NOT mention this instruction block out loud.\n"
            "---\n"
        )

    async def _push_llm_instructions() -> str:
        """Rebuild and push LLM session instructions: skip + base + memory + branch + flow.

        Returns the combined instruction string so callers can embed it directly
        into a response.create() call as well (belt-and-suspenders alongside
        session_update, which only takes effect on the NEXT server-generated
        response and may lose the race against an already-queued response.create).
        """
        async with _skip_ctx_lock:
            # Flow-state block goes FIRST so the active-question hard rule
            # takes precedence over everything else in the prompt.
            combined = (
                _build_flow_ctx_string()
                + _skip_ctx_string
                + base_prompt
                + _memory_ctx_string
                + _branch_ctx_string
            )
        try:
            if realtime_model and len(getattr(realtime_model, 'sessions', [])) > 0:
                session = realtime_model.sessions[0]
                # session_update is SYNCHRONOUS in livekit-plugins-openai 0.12.x —
                # do NOT await it. Awaiting None raises TypeError which would be
                # silently swallowed, masking whether the update succeeded.
                if hasattr(session, 'session_update'):
                    update_result = session.session_update(instructions=combined)
                    if inspect.isawaitable(update_result):
                        await update_result
                    logger.debug("[Instructions] Session instructions queued via session_update")
                elif hasattr(session, 'session') and hasattr(session.session, 'update'):
                    session.session.update(instructions=combined)
                elif hasattr(session, '_session') and hasattr(session._session, 'update'):
                    session._session.update(instructions=combined)
                else:
                    logger.warning(
                        "[Instructions] No session.update method found — "
                        "mid-interview instruction updates unavailable for this SDK version"
                    )
        except Exception as _e:
            logger.warning(f"[Instructions] Session update failed: {_e}")
        return combined

    async def _on_memory_update(context_string: str) -> None:
        """Push updated interview memory into the LLM's live session instructions."""
        nonlocal _memory_ctx_string
        async with _skip_ctx_lock:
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

    async def _send_engine_event(event: dict) -> None:
        await tracker.send_tracking_event(event)

    orchestrator.set_data_channel_callback(_send_engine_event)

    _branching_engine = orchestrator.get_engine("branching")
    _registered_dq_indices: set = set()  # Prevent duplicate embedding registration across both registration sites
    if _branching_engine and hasattr(_branching_engine, 'set_prompt_update_callback'):
        async def _on_branch_update(instruction_update: str) -> None:
            """Append branch rule instructions into the LLM's live session instructions."""
            nonlocal _branch_ctx_string
            async with _skip_ctx_lock:
                _branch_ctx_string += instruction_update
                if len(_branch_ctx_string) > _MAX_BRANCH_CTX_CHARS:
                    blocks = _branch_ctx_string.split("\n\n---")
                    while len("\n\n---".join(blocks)) > _MAX_BRANCH_CTX_CHARS:
                        if len(blocks) <= 1:
                            _branch_ctx_string = blocks[0][:_MAX_BRANCH_CTX_CHARS]
                            break
                        blocks.pop(0)
                    else:
                        _branch_ctx_string = "\n\n---".join(blocks)
            await _push_llm_instructions()
            # Register only newly-seen dynamic questions with the matcher (dedup via _registered_dq_indices)
            if matcher is not None:
                for dq in orchestrator.get_dynamic_questions():
                    dq_idx = dq.get("_dynamic_index")
                    dq_text = dq.get("question", "").strip()
                    if dq_idx and dq_text and dq_idx not in _registered_dq_indices and hasattr(matcher, 'add_dynamic_question'):
                        try:
                            result = matcher.add_dynamic_question(dq_text, dq_idx)
                            if asyncio.iscoroutine(result):
                                await result
                            _registered_dq_indices.add(dq_idx)  # only mark registered after success
                        except Exception as _dq_exc:
                            logger.warning(f"[Branching] Failed to register dynamic Q{dq_idx}: {_dq_exc}")
            # Keep tracker in sync with the true question count (static + dynamic)
            tracker.total_questions = len(questions) + len(orchestrator.get_dynamic_questions())
            logger.debug(f"[QuestionTracker] total_questions updated to {tracker.total_questions}")
        _branching_engine.set_prompt_update_callback(_on_branch_update)
        logger.info("[Branching] Prompt-update callback wired to LLM session")

    # Initialize engines in background — does NOT block agent startup
    engine_init_task = _create_owned_task(
        orchestrator.initialize(interview_context),
        name="orchestrator_initialize",
    )

    def _log_engine_init_result(task: asyncio.Task) -> None:
        if task.cancelled():
            logger.warning("[Engines] Orchestrator init task was cancelled — engines inactive")
        elif task.exception():
            logger.error(
                f"[Engines] Orchestrator init failed: {task.exception()}",
                exc_info=task.exception(),
            )
        else:
            logger.info("[Engines] Orchestrator initialized: SentimentEngine + BranchingEngine + InterviewMemoryEngine")

    engine_init_task.add_done_callback(_log_engine_init_result)
    # ──────────────────────────────────────────────────────────────────────────

    # Initialize matcher_future as None - will be set by background task
    matcher_future = None
    matcher = None  # Will hold the actual matcher once ready

    # Create async task for matcher initialization that runs in background
    async def initialize_matcher_async():
        """Initialize the semantic matcher in the background after agent starts."""
        nonlocal matcher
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
                timeout_seconds = float(os.getenv('MATCHER_INIT_TIMEOUT', '8.0'))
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
                # Register any dynamic questions that may have been added before the matcher was ready
                for dq in orchestrator.get_dynamic_questions():
                    dq_idx = dq.get("_dynamic_index") or dq.get("index") or dq.get("question_index")
                    dq_text = dq.get("question", "").strip()
                    if dq_idx and dq_text and dq_idx not in _registered_dq_indices and hasattr(matcher, "add_dynamic_question"):
                        try:
                            result = matcher.add_dynamic_question(dq_text, dq_idx)
                            if asyncio.iscoroutine(result):
                                await result
                            _registered_dq_indices.add(dq_idx)  # only mark registered after success
                        except Exception as _dyn_exc:
                            logger.warning(f"[MatcherInit] Failed to register dynamic Q{dq_idx}: {_dyn_exc}")
                logger.info("[MatcherInit] Registered pre-existing dynamic questions with matcher")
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
            raise
    
    # Track state for question monitoring
    current_question = None
    questions_asked = set()
    questions_completed = set()
    # Questions that have a real participant response in the active slot.
    # This is used for completion gating so we don't auto-finish just because
    # the agent asked all questions quickly.
    questions_with_user_response = set()
    # Per-question flow guard so we only schedule one "ask next question" nudge
    # if the model gets stuck in acknowledgement-only replies.
    nudge_scheduled_for_question = set()
    # Questions where SmartSkip already fired a retrigger — FlowGuard must not
    # issue a competing response.create() on the same question.
    smart_skip_retriggered_for_question: set = set()
    last_agent_speech = ""
    last_agent_speech_key = ""
    last_agent_speech_ts = 0.0
    questions_answered_by_user = set()  # Smart Skip — questions the user pre-answered
    last_user_speech = ""               # deduplication guard for user speech events
    last_user_speech_key = ""
    last_user_speech_ts = 0.0
    # Guard against back-to-back recovery nudges when multiple handlers race.
    last_recovery_nudge_ts = 0.0
    # After a recovery prompt is issued, suppress follow-up registration for a
    # short window so the recovery speech itself is not mistaken for a probe.
    _suppress_follow_up_until_ts = 0.0
    # How many blocking follow-ups have been registered per question.
    # Once a question hits 1, additional follow-ups are not registered as blocking
    # so FlowGuard can still nudge forward rather than looping indefinitely.
    _follow_up_counts: dict[int, int] = {}
    # Set to True the first time any agent speech is committed (synchronously).
    # Used to guard engine processing: pre-interview user utterances (before the
    # agent has spoken at all) have no question context and must not be processed
    # through sentiment/memory/branching engines.
    _agent_has_spoken = False
    # Track per-expected-index acceptance smoothing for non-English
    expected_max_scores = {}
    expected_attempts = {}

    async def _handle_question_transition(prev_q: int, new_q: int, *, reason: str = "unknown") -> None:
        """
        Called when agent transitions from prev_q to new_q.
        Marks prev_q completed, finalizes its memory summary.
        Guards against double-completion with _transition_lock.
        """
        nonlocal _skip_ctx_string
        _follow_up_counts.pop(prev_q, None)
        async with _transition_lock:
            if not prev_q or prev_q == new_q or prev_q in questions_completed:
                return
            if prev_q not in questions_asked:
                logger.warning(f"[QuestionTracker] Skipping completion for Q{prev_q} - was never started")
                return

            logger.info(f"[QuestionTracker] Question {prev_q} completed (transition to Q{new_q})")
            logger.info(
                f"[FlowDebug] transition prev_q={prev_q} new_q={new_q} "
                f"expected_next={prev_q + 1} reason={reason}"
            )
            _create_owned_task(
                tracker.mark_question_completed(prev_q),
                name=f"tracker_complete_q{prev_q}",
            )
            questions_completed.add(prev_q)
            flow_state.begin_transition()
            if interview_context:
                async with interview_context._lock:
                    interview_context.questions_completed.add(prev_q)
            # New question has started; clear stale nudge markers for earlier questions.
            nudge_scheduled_for_question.discard(prev_q)

        # Push "do not re-ask" instruction to LLM so it never repeats a completed question
        if prev_q <= len(questions):
            _q_text_for_llm = questions[prev_q - 1].get('question', f'Question {prev_q}')
        else:
            _dq_map = {
                dq.get('_dynamic_index'): dq.get('question', '')
                for dq in orchestrator.get_dynamic_questions()
            }
            _q_text_for_llm = _dq_map.get(prev_q) or f'Question {prev_q}'
        _completed_block = (
            f"\n\n---\n## Already Answered — Internal Flow State Only\n"
            f"Q{prev_q} has been answered by the participant: \"{_q_text_for_llm[:100]}\"\n"
            "Do NOT ask this question again. Move to the next unanswered question.\n"
            "Do NOT say any of this internal tracking information out loud.\n---"
        )
        async with _skip_ctx_lock:
            _skip_ctx_string += _completed_block
            if len(_skip_ctx_string) > _MAX_SKIP_CTX_CHARS:
                skip_blocks = _skip_ctx_string.split("\n\n---")
                while len("\n\n---".join(skip_blocks)) > _MAX_SKIP_CTX_CHARS:
                    if len(skip_blocks) <= 1:
                        _skip_ctx_string = skip_blocks[0][:_MAX_SKIP_CTX_CHARS]
                        break
                    skip_blocks.pop(0)
                else:
                    _skip_ctx_string = "\n\n---".join(skip_blocks)
        await _push_llm_instructions()

        _mem = orchestrator.get_engine("memory")
        if _mem is not None and interview_context:
            if prev_q <= len(questions):
                _prev_q_text = questions[prev_q - 1].get('question', '')
            else:
                _dq_map_mem = {
                    dq.get('_dynamic_index'): dq.get('question', '')
                    for dq in orchestrator.get_dynamic_questions()
                }
                _prev_q_text = _dq_map_mem.get(prev_q, '')
            _t = _track_task(asyncio.create_task(
                _mem.finalize_question_summary(prev_q, _prev_q_text, interview_context)
            ))
            _t.add_done_callback(lambda t: (
                logger.warning(f"[Memory] finalize_question_summary failed: {t.exception()}")
                if not t.cancelled() and t.exception() else None
            ))

    # Handler for when agent speaks
    def on_agent_speech_committed(msg):
        """Handle agent speech events for question tracking with non-blocking compute"""
        nonlocal current_question, questions_asked, questions_completed, last_agent_speech, last_agent_speech_key, last_agent_speech_ts, _agent_has_spoken

        logger.info(f"[QuestionTracker] Speech event received - cleanup_started={cleanup_started}")

        # Don't process if cleanup has started
        if cleanup_started:
            logger.info("[QuestionTracker] Ignoring speech - cleanup in progress")
            return

        agent_text = msg.content if hasattr(msg, 'content') else str(msg)
        logger.info(f"[QuestionTracker] Extracted text length: {len(agent_text)}")

        # Sanitize for logging to prevent PII exposure
        logger.info(f"[QuestionTracker] Agent speech: {sanitize_for_logging(agent_text, 80)}")

        _agent_text_key = " ".join(agent_text.casefold().split())
        if agent_text == last_agent_speech or _agent_text_key == last_agent_speech_key:
            logger.info("[QuestionTracker] Skipping duplicate speech")
            return
        last_agent_speech = agent_text
        last_agent_speech_key = _agent_text_key
        last_agent_speech_ts = time.monotonic()
        _agent_has_spoken = True  # synchronous — safe for user-speech guard

        logger.info(f"[QuestionTracker] Processing speech for question detection")

        def _matches_expected_question_intent(text: str, expected_q: int) -> bool:
            """Heuristic fallback for paraphrased expected-question prompts."""
            if expected_q < 1:
                return False
            _total_q = len(questions) + len(orchestrator.get_dynamic_questions())
            if expected_q > _total_q:
                return False
            _t = " ".join((text or "").casefold().split())
            if not _t:
                return False

            if expected_q <= len(questions):
                _q_text = " ".join((questions[expected_q - 1].get("question", "") or "").casefold().split())
            else:
                _dq_map = {
                    dq.get("_dynamic_index"): dq.get("question", "")
                    for dq in orchestrator.get_dynamic_questions()
                }
                _q_text = " ".join((_dq_map.get(expected_q, "") or "").casefold().split())

            # Intent bundles for common interview prompts (kept conservative).
            _difficulty_terms = ("difficult", "difficulty", "challenge", "challenges", "issue", "issues", "problem", "problems", "trouble")
            _improve_terms = ("additional", "improvement", "improvements", "feature", "features", "would you like", "wish", "could add")
            _useful_terms = ("most useful", "useful", "feature", "stand out", "why")
            _intro_terms = ("initial thoughts", "first impression", "new features", "convo v3")

            if any(x in _q_text for x in _difficulty_terms) and any(x in _t for x in _difficulty_terms):
                return True
            if any(x in _q_text for x in _improve_terms) and any(x in _t for x in _improve_terms):
                return True
            if any(x in _q_text for x in _useful_terms) and any(x in _t for x in _useful_terms):
                return True
            if any(x in _q_text for x in _intro_terms) and any(x in _t for x in _intro_terms):
                return True
            return False

        def _looks_like_rating_prompt(text: str) -> bool:
            _t = " ".join((text or "").casefold().split())
            if not _t:
                return False
            _rating_terms = (
                "scale of",
                "1 to 10",
                "one to ten",
                "rate",
                "rating",
                "how likely are you to recommend",
                "recommend convo",
            )
            return any(_k in _t for _k in _rating_terms)

        async def _process_agent_speech():
            nonlocal current_question, questions_asked, questions_completed, matcher
            logger.info("[QuestionTracker] Starting async speech processing")

            try:
                # Shield-based matcher_future check: handles already-failed futures without
                # misleadingly reporting them as timeout.
                matcher_ready = False
                if matcher_future is not None:
                    if matcher_future.done():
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
                        # Non-blocking check — if matcher isn't ready yet, use fallback.
                        # Blocking here would delay question detection on every agent
                        # utterance until the matcher finishes initializing.
                        logger.info("[QuestionTracker] Matcher not ready yet — using fallback this turn")
                else:
                    logger.info("[QuestionTracker] Matcher not yet initialized — using fallback")

                # If matcher not ready, use fallback behavior
                if not matcher_ready:
                    logger.info("[QuestionTracker] Using fallback question detection")
                    detected_question = None
                    agent_lower = agent_text.lower()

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

                    if detected_question:
                        if detected_question not in questions_asked:
                            logger.info(f"[QuestionTracker] Question {detected_question} started (fallback)")
                            flow_state.start_main_question(detected_question)
                            _create_owned_task(
                                tracker.mark_question_started(detected_question),
                                name=f"tracker_start_q{detected_question}",
                            )
                            questions_asked.add(detected_question)
                            if interview_context:
                                async with interview_context._lock:
                                    interview_context.questions_asked.add(detected_question)
                            await _handle_question_transition(
                                current_question, detected_question, reason="fallback_keyword"
                            )
                            current_question = detected_question
                            flow_state.main_question_delivered(detected_question)
                    return  # Exit early for fallback

                # Matcher is ready - use normal processing
                # Read thresholds directly — these may have been overridden by
                # initialize_matcher_async based on language pair, so we read from
                # os.environ to pick up those per-interview overrides.
                from os import getenv
                th_en = _TH_EN_DEFAULT
                th_non_en = _TH_NON_EN_DEFAULT
                try:
                    th_en = float(getenv('QUESTION_MATCHER_THRESHOLD', str(_TH_EN_DEFAULT)))
                    th_non_en = float(getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', str(_TH_NON_EN_DEFAULT)))
                except (ValueError, TypeError):
                    pass
                is_english = (participant_lang or 'en').lower().startswith('en')
                lang_threshold = th_en if is_english else th_non_en

                logger.info(f"[QuestionTracker] Language: {participant_lang}, Threshold: {lang_threshold}")

                expected_idx = 1 if current_question is None else current_question + 1
                logger.info(f"[QuestionTracker] Checking for question match (expected_idx={expected_idx})")

                # Combine three exclusion sources:
                #   already_asked   — questions the agent already presented
                #   smart_skip      — questions the user voluntarily answered early
                #   branch_skipped  — questions the BranchingEngine decided to skip
                already_asked_indices = questions_asked.copy()
                smart_skip_indices = questions_answered_by_user.copy()
                branch_skipped = orchestrator.get_questions_to_skip()
                all_excluded = compute_agent_detection_exclusions(
                    already_asked=already_asked_indices,
                    branch_skipped=branch_skipped,
                )
                logger.info(
                    f"[QuestionTracker] Excluding {len(already_asked_indices)} asked + "
                    f"{len(smart_skip_indices)} smart-skipped + "
                    f"{len(branch_skipped)} branch-skipped = {len(all_excluded)} total"
                )
                if smart_skip_indices:
                    logger.info(f"[SmartSkip] User pre-answered: {sorted(smart_skip_indices)}")

                transition_reason = "semantic_match"
                try:
                    if hasattr(matcher, 'find_question_in_speech_async'):
                        logger.info("[QuestionTracker] Using async matcher method")
                        detected_question = await matcher.find_question_in_speech_async(
                            agent_text,
                            exclude_indices=all_excluded,
                        )
                    else:
                        logger.info("[QuestionTracker] Using sync matcher method via thread")
                        detected_question = await asyncio.wrap_future(
                            _THREAD_POOL.submit(matcher.find_question_in_speech, agent_text, all_excluded)
                        )
                except Exception as e:
                    logger.warning(f"[QuestionTracker] Error detecting question: {e}")
                    detected_question = None

                logger.info(f"[QuestionTracker] Detection result: {detected_question}")

                if (
                    detected_question is not None
                    and current_question is not None
                    and flow_state.follow_up_parent == current_question
                    and detected_question != current_question
                ):
                    # Check if this is the natural next question — agent decided follow-up is done
                    _fu_skip_now = questions_answered_by_user | orchestrator.get_questions_to_skip()
                    _fu_total = len(questions) + len(orchestrator.get_dynamic_questions())
                    _expected_after_fu = current_question + 1
                    while _expected_after_fu <= _fu_total and _expected_after_fu in _fu_skip_now:
                        _expected_after_fu += 1

                    if detected_question == _expected_after_fu:
                        # Agent naturally moved to the expected next question — accept it and
                        # implicitly resolve the follow-up instead of forcing a backward reset.
                        logger.info(
                            f"[QuestionTracker] Follow-up on Q{current_question} implicitly resolved: "
                            f"agent moved to expected next Q{detected_question}"
                        )
                        flow_state.resolve_follow_up(None)
                        transition_reason = "followup_implicit_resolution"
                        # detected_question stays as-is — normal transition handling proceeds below
                    else:
                        logger.warning(
                            f"[QuestionTracker] Prevented forward jump Q{current_question} -> Q{detected_question}; "
                            f"follow-up on Q{current_question} still active "
                            f"(expected Q{_expected_after_fu})"
                        )
                        detected_question = None
                        transition_reason = "active_followup_guard"
                        await _issue_recovery_to_question(
                            current_question, reason="active_followup_prevented_transition"
                        )

                # Deterministic starter fallback: some opening prompts can be
                # conversational enough that semantic matching returns None
                # even though the agent clearly asked Q1.
                if detected_question is None and current_question is None:
                    _intro_lower = agent_text.lower()
                    _q1_intro_cues = (
                        "initial thoughts",
                        "new features in convo v3",
                        "new features of convo v3",
                        "what are your initial thoughts",
                    )
                    if any(_cue in _intro_lower for _cue in _q1_intro_cues):
                        detected_question = 1
                        transition_reason = "q1_intro_fallback"
                        logger.info("[QuestionTracker] Fallback detected Q1 from intro phrasing")

                # Expected-question fallback after a meaningful participant answer:
                # if the agent asks the expected next question in paraphrased words,
                # semantic matching can miss it and stall flow on the previous question.
                if (
                    detected_question is None
                    and current_question is not None
                    and current_question in questions_with_user_response
                    and flow_state.follow_up_parent != current_question
                ):
                    _expected_q = current_question + 1
                    _skip_now = questions_answered_by_user | orchestrator.get_questions_to_skip()
                    _total_q = len(questions) + len(orchestrator.get_dynamic_questions())
                    if _expected_q <= _total_q and _expected_q not in _skip_now:
                        if _matches_expected_question_intent(agent_text, _expected_q):
                            detected_question = _expected_q
                            transition_reason = "expected_intent_fallback"
                            logger.info(
                                f"[QuestionTracker] Fallback detected expected Q{_expected_q} from intent cues"
                            )

                # Recovery: if detection failed because the agent asked a smart-skipped
                # question anyway (e.g., interrupt arrived too late), re-run the matcher
                # without smart-skip exclusions so state advances to the correct question.
                # Two guards prevent this running on the closing speech:
                # 1. closing_speech_event is already set (happy path)
                # 2. The speech itself matches closing patterns — checked inline here
                #    because closing_speech_event is set LATER in this same handler
                #    (closing pattern detection runs after this block), so it may not
                #    be set yet even when the speech is clearly a farewell.
                _recovery_lower = agent_text.lower()
                _is_closing_speech = any(p in _recovery_lower for p in [
                    "that concludes", "this concludes", "interview is complete",
                    "thank you for your time", "thank you for participating",
                    "thank you for taking", "that's all the questions",
                    "those are all the questions", "we've covered all",
                    "covers everything", "this conversation is complete",
                    "that covers everything",
                ])
                if detected_question is None and questions_answered_by_user and not closing_speech_event.is_set() and not _is_closing_speech:
                    try:
                        recovery_excluded = questions_asked.copy()
                        recovery_q = await matcher.find_question_in_speech_async(
                            agent_text, exclude_indices=recovery_excluded
                        )
                        if recovery_q and recovery_q in questions_answered_by_user:
                            logger.warning(
                                f"[SmartSkip] Agent asked smart-skipped Q{recovery_q} "
                                f"— recovering state tracking"
                            )
                            detected_question = recovery_q
                            transition_reason = "smart_skip_recovery"
                    except Exception as _rec_exc:
                        logger.debug(f"[SmartSkip] Recovery check failed (non-fatal): {_rec_exc}")

                if detected_question is not None:
                    _branch_skipped_now = orchestrator.get_questions_to_skip()
                    if detected_question in questions_answered_by_user or detected_question in _branch_skipped_now:
                        _recover_target = _next_uncovered_question(current_question or 0)
                        logger.warning(
                            f"[QuestionTracker] Agent asked skipped/already-covered Q{detected_question}; "
                            f"recovering to Q{_recover_target or current_question}"
                        )
                        detected_question = None
                        transition_reason = "covered_question_guard"
                        if _recover_target is not None:
                            await _issue_recovery_to_question(
                                _recover_target,
                                reason="covered_question_asked",
                            )

                # Guard: if matcher maps a rating-style utterance to the expected
                # next question but that expected question is not rating-like, keep
                # the tracker on the current question and recover.
                if detected_question is not None and current_question is not None:
                    _expected_next = current_question + 1
                    if detected_question == _expected_next and _looks_like_rating_prompt(agent_text):
                        if _expected_next <= len(questions):
                            _expected_q_text = questions[_expected_next - 1].get("question", "")
                        else:
                            _dq_map = {
                                dq.get("_dynamic_index"): dq.get("question", "")
                                for dq in orchestrator.get_dynamic_questions()
                            }
                            _expected_q_text = _dq_map.get(_expected_next, "")
                        if not _looks_like_rating_prompt(_expected_q_text):
                            logger.warning(
                                f"[QuestionTracker] Rejected rating-style prompt mapped to Q{_expected_next}; "
                                f"recovering to Q{current_question}"
                            )
                            detected_question = None
                            transition_reason = "rating_prompt_mismatch_guard"
                            await _issue_recovery_to_question(
                                current_question,
                                reason="rating_prompt_mismatch",
                            )

                # Guard: do not allow transitioning away from the current question
                # unless the current question is actually covered by participant
                # answer/skip. This prevents "Q3 got interrupted and jumped to Q5".
                if (
                    detected_question is not None
                    and current_question is not None
                    and detected_question != current_question
                ):
                    _branch_skipped_now = orchestrator.get_questions_to_skip()
                    _current_is_covered = (
                        current_question in questions_with_user_response
                        or current_question in questions_answered_by_user
                        or current_question in _branch_skipped_now
                    )
                    if not _current_is_covered:
                        logger.warning(
                            f"[QuestionTracker] Prevented transition Q{current_question} -> Q{detected_question}; "
                            f"Q{current_question} not covered yet — recovering to current question"
                        )
                        detected_question = None
                        transition_reason = "unanswered_current_guard"
                        await _issue_recovery_to_question(
                            current_question, reason="current_unanswered_prevented_transition"
                        )

                # Guard against accidental forward jumps (e.g., Q1 -> Q3) caused by
                # semantic over-match. We only allow a jump when the intermediate
                # expected question was explicitly skipped (smart-skip or branching).
                if detected_question is not None and current_question is not None:
                    expected_next = current_question + 1
                    if detected_question > expected_next:
                        _branch_skipped_now = orchestrator.get_questions_to_skip()
                        _expected_is_skipped = (
                            expected_next in questions_answered_by_user
                            or expected_next in _branch_skipped_now
                        )
                        if not _expected_is_skipped:
                            logger.warning(
                                f"[QuestionTracker] Prevented forward jump Q{current_question} -> Q{detected_question}; "
                                f"keeping tracker on Q{current_question} and recovering to Q{expected_next}"
                            )
                            # Do not coerce tracker state to a question that may not have
                            # actually been asked. Keep state stable and explicitly recover.
                            detected_question = None
                            transition_reason = "forward_jump_ignored"
                            await _issue_recovery_to_question(
                                expected_next, reason="forward_jump_prevented"
                            )

                # Re-run the active follow-up guard after all fallback and recovery
                # paths. Some later heuristics can assign a new detected_question
                # after the first guard already blocked a transition.
                if (
                    detected_question is not None
                    and current_question is not None
                    and flow_state.follow_up_parent == current_question
                    and detected_question != current_question
                ):
                    logger.warning(
                        f"[QuestionTracker] Re-blocked transition Q{current_question} -> Q{detected_question}; "
                        f"follow-up on Q{current_question} still active after fallback"
                    )
                    detected_question = None
                    transition_reason = "active_followup_guard_post_fallback"
                    await _issue_recovery_to_question(
                        current_question, reason="active_followup_post_fallback"
                    )

                # Let the loop breathe between heavy steps
                await asyncio.sleep(0)

                # Only check for follow-up if no main question was detected and matcher is available
                is_follow_up = False
                if not detected_question and matcher:
                    try:
                        if hasattr(matcher, 'is_follow_up_question'):
                            is_follow_up = await asyncio.wrap_future(
                                _THREAD_POOL.submit(matcher.is_follow_up_question, agent_text)
                            )
                    except Exception as _fu_exc:
                        logger.debug(f"[QuestionTracker] Follow-up detection failed (non-fatal): {_fu_exc}")
                        is_follow_up = False

                if (
                    not detected_question
                    and not is_follow_up
                    and current_question is not None
                    and looks_like_follow_up_prompt(agent_text)
                ):
                    is_follow_up = True
                    logger.info(
                        f"[QuestionTracker] Heuristic detected follow-up for question {current_question}"
                    )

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
                        flow_state.start_main_question(detected_question)
                        _create_owned_task(
                            tracker.mark_question_started(detected_question),
                            name=f"tracker_start_q{detected_question}",
                        )
                        questions_asked.add(detected_question)
                        if interview_context:
                            async with interview_context._lock:
                                interview_context.questions_asked.add(detected_question)
                        await _handle_question_transition(
                            current_question, detected_question, reason=transition_reason
                        )
                        current_question = detected_question
                        flow_state.main_question_delivered(detected_question)
                        await _push_llm_instructions()

                elif is_follow_up and current_question:
                    # Suppress follow-up registration if we just issued a recovery prompt.
                    # Recovery speech often sounds like a probe and would lock the state machine
                    # into a blocking follow-up loop on the question we're trying to escape.
                    if time.monotonic() < _suppress_follow_up_until_ts:
                        logger.info(
                            f"[QuestionTracker] Follow-up suppressed on Q{current_question} "
                            f"(within recovery window)"
                        )
                    elif _follow_up_counts.get(current_question, 0) >= 1:
                        # Hard cap: 1 blocking follow-up per question is enough.
                        # Additional probes are logged but not registered as blocking so
                        # FlowGuard can still nudge forward instead of looping indefinitely.
                        logger.info(
                            f"[QuestionTracker] Follow-up limit reached for Q{current_question} "
                            f"({_follow_up_counts[current_question]} already) — not registering as blocking"
                        )
                    elif flow_state.register_follow_up(
                        prompt_key=_agent_text_key,
                        parent_question=current_question,
                    ):
                        _follow_up_counts[current_question] = _follow_up_counts.get(current_question, 0) + 1
                        logger.info(
                            f"[QuestionTracker] Follow-up for question {current_question} is now blocking "
                            f"(count: {_follow_up_counts[current_question]})"
                        )
                        nudge_scheduled_for_question.discard(current_question)
                        await _push_llm_instructions()
                    else:
                        logger.debug(f"[QuestionTracker] Follow-up for question {current_question}")

                # ── Closing speech detection ──────────────────────────────────
                # If this looks like the agent's final thank-you/conclusion message,
                # signal the monitor so it can proceed immediately instead of waiting
                # for the fixed timeout.
                if not closing_speech_event.is_set():
                    _closing_patterns = [
                        "that concludes", "this concludes", "interview is complete",
                        "interview is now complete", "thank you for your time",
                        "thank you for participating", "thank you for taking the time",
                        "that's all the questions", "those are all the questions",
                        "we've covered all", "we have covered all",
                        "thanks again for the feedback",
                        "have a great day ahead",
                        "hope you have a great day",
                    ]
                    _lower = agent_text.lower()
                    if any(p in _lower for p in _closing_patterns):
                        # Only signal completion if the interview is actually near the end.
                        # Acknowledging mid-interview can match closing patterns accidentally
                        # (e.g. "we've covered all your feedback on Q3") causing the monitor
                        # to proceed before Q5 is asked.
                        _bs_snap = orchestrator.get_questions_to_skip() if orchestrator else set()
                        _covered_now = len(questions_with_user_response | questions_answered_by_user | _bs_snap)
                        _total_now = len(questions) + len(orchestrator.get_dynamic_questions() if orchestrator else [])
                        if _covered_now >= _total_now:
                            logger.info("[QuestionTracker] Closing speech detected — signalling monitor")
                            flow_state.begin_closing()
                            closing_speech_event.set()
                        else:
                            logger.debug(
                                f"[QuestionTracker] Closing pattern matched mid-interview "
                                f"({_covered_now}/{_total_now} covered) — ignoring"
                            )
                            _next_q = 1 if current_question is None else current_question + 1
                            _skip_now = questions_answered_by_user | orchestrator.get_questions_to_skip()
                            while _next_q <= _total_now and _next_q in _skip_now:
                                _next_q += 1
                            if _next_q <= _total_now:
                                await _issue_recovery_to_question(
                                    _next_q, reason="premature_closing_speech"
                                )
                # ─────────────────────────────────────────────────────────────

            except Exception as e:
                logger.error(f"[QuestionTracker] Error in speech processing: {e}", exc_info=True)

        # Schedule heavy processing in the background to avoid event loop blocking
        logger.info("[QuestionTracker] Creating async task for speech processing")
        try:
            # Prune completed tasks to prevent unbounded memory growth
            task = _create_owned_task(
                _process_agent_speech(),
                name="process_agent_speech",
            )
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

    # Handler for participant speech.
    # Two background tasks run in parallel every time the user finishes speaking:
    #   1. Engine pipeline  — SentimentEngine scores the utterance, BranchingEngine
    #      evaluates rules and may skip / insert questions for the next turn.
    #   2. Smart Skip       — checks whether the user's response already covered a
    #      future question, so the agent can skip it gracefully.
    def on_user_speech_committed(msg):
        """Handle participant speech: run engines + Smart Skip detection."""
        nonlocal questions_answered_by_user, questions_with_user_response, last_user_speech, last_user_speech_key, last_user_speech_ts

        if cleanup_started:
            return

        user_text = msg.content if hasattr(msg, 'content') else str(msg)

        # Ignore noise, but keep short valid answers ("yes", "no", "8/10", etc.)
        # configurable via USER_SPEECH_MIN_CHARS for different ASR quality profiles.
        _stripped_user_text = user_text.strip() if user_text else ""
        if not _stripped_user_text:
            return
        if len(_stripped_user_text) < _USER_SPEECH_MIN_CHARS_DEFAULT:
            logger.info(
                f"[UserSpeech] Ignored short utterance "
                f"({len(_stripped_user_text)} chars < min {_USER_SPEECH_MIN_CHARS_DEFAULT})"
            )
            return
        _user_text_key = " ".join(user_text.casefold().split())
        if user_text == last_user_speech or _user_text_key == last_user_speech_key:
            return
        last_user_speech = user_text
        last_user_speech_key = _user_text_key
        last_user_speech_ts = time.monotonic()

        # Snapshot shared state NOW (synchronously, before any async awaits).
        # The agent may advance to the next question while the skip-detection
        # task waits for matcher initialisation (up to 3 s). If we read
        # current_question or questions_asked inside the task after those
        # awaits, Q2 may already be in questions_asked and current_question,
        # which causes: (a) Q2 being excluded from detection, and (b) Q2 being
        # silently discarded by newly_answered.discard(current_question).
        _current_q_snapshot: int | None = current_question
        _exclude_snapshot: set = (
            questions_asked | questions_answered_by_user | orchestrator.get_questions_to_skip()
        )
        _expected_next_snapshot: int | None = (1 if _current_q_snapshot is None else _current_q_snapshot + 1)

        logger.info(f"[UserSpeech] Processing participant response ({len(user_text)} chars)")
        logger.info(
            f"[FlowDebug] user_answer chars={len(_stripped_user_text)} "
            f"current_q={_current_q_snapshot} expected_next={_expected_next_snapshot}"
        )

        def _is_low_content_ack(_text: str) -> bool:
            """Heuristic: very short acknowledgements should not count as an answer."""
            _norm = " ".join((_text or "").strip().casefold().split())
            if not _norm:
                return True
            # Strip punctuation so "thank you." and "okay!" match the same as "thank you"/"okay"
            _norm_clean = re.sub(r"[^\w\s]", " ", _norm)
            _norm_clean = " ".join(_norm_clean.split())
            _tokens = _norm_clean.split() if _norm_clean else _norm.split()
            if re.search(r"\d", _norm_clean):
                return False
            if len(_tokens) > 5:
                return False
            _ack_phrases = {
                "ok", "okay", "sure",
                "got it", "sounds good", "all good", "thank you", "thanks",
                "thanks for clarifying", "alright", "fine", "cool",
                "bye", "goodbye", "hi", "hello", "hey", "great", "nice",
                "interesting", "i see", "i understand", "understood",
            }
            return _norm_clean in _ack_phrases or _norm in _ack_phrases

        def _is_direct_short_answer(_text: str) -> bool:
            """Short but valid content answers (common in interviews)."""
            _norm = " ".join((_text or "").strip().casefold().split())
            if not _norm:
                return False
            # Normalize punctuation so "nothing.", "no!", "8/10." are treated
            # the same as "nothing", "no", "8/10".
            _norm_clean = re.sub(r"[^\w\s/]", " ", _norm)
            _norm_clean = " ".join(_norm_clean.split())
            if not _norm_clean:
                return False
            _direct = {
                "no", "nope", "nah",
                "none", "nothing", "never",
            }
            if _norm_clean in _direct or _norm in _direct:
                return True
            # Numeric ratings like "8", "8/10", "10"
            if bool(re.fullmatch(r"\d{1,2}(/\d{1,2})?", _norm_clean)):
                return True
            return False

        def _has_rating_and_reason(_text: str) -> bool:
            """
            Deterministic check for: user provided a numeric rating plus rationale.
            Used to smart-skip rating follow-ups without relying only on embeddings.
            """
            _norm = " ".join((_text or "").strip().casefold().split())
            if not _norm:
                return False

            _has_rating = bool(re.search(r"\b(?:10|[0-9])(?:\s*/\s*10)?\b", _norm))
            if not _has_rating:
                return False

            _tokens = _norm.split()
            _reason_markers = (
                "because", "since", "as", "but", "except", "if", "when", "due to",
                "problem", "issue", "missing", "lack", "could", "would", "should",
                "needs", "need", "not", "don't", "doesn't",
            )
            _has_reason_marker = any(_m in _norm for _m in _reason_markers)
            return len(_tokens) >= 8 and _has_reason_marker

        def _is_rating_style_question(_question_text: str) -> bool:
            """Identify rating/rating-follow-up questions for deterministic SmartSkip."""
            _q = " ".join((_question_text or "").strip().casefold().split())
            if not _q:
                return False
            _rating_tokens = ("rate", "rating", "scale", "score", "recommend")
            _followup_phrases = (
                "not quite a 10",
                "not a 10",
                "why not 10",
                "what makes it not",
                "what keeps it from",
                "why did you give",
            )
            return any(_t in _q for _t in _rating_tokens) or any(_p in _q for _p in _followup_phrases)

        # ── Task 1: Sentiment + Branching engines ──────────────────────────────
        async def _run_engines_on_user_speech():
            """Pass the utterance to all registered engines in order."""
            nonlocal questions_with_user_response
            # Engine processing (sentiment, memory, completeness) requires that the
            # agent has already spoken. Pre-interview utterances (before the agent's
            # first turn) have no question context and must not be processed through
            # sentiment/memory/branching — doing so anchors data to a null question.
            # Note: _agent_has_spoken is set synchronously in on_agent_speech_committed
            # so it is always accurate even when the async question-detection task has
            # not yet resolved current_question.
            if not _agent_has_spoken:
                logger.info("[UserSpeech] Skipping engine processing — agent hasn't spoken yet")
                return

            async def _nudge_next_question_if_stuck(answered_q: int) -> None:
                """If the model stays on the same question after an answer, nudge it forward."""
                try:
                    if not flow_state.allows_nudge(answered_q):
                        nudge_scheduled_for_question.discard(answered_q)
                        logger.info(
                            f"[FlowGuard] Q{answered_q}: nudge suppressed "
                            f"(phase={flow_state.phase.value}, follow_up_parent={flow_state.follow_up_parent})"
                        )
                        return
                    # SmartSkip already issued a response.create() for this question.
                    # Rather than a fixed delay, poll for the agent's next speech event:
                    # - If agent speaks and question transitioned → no nudge needed
                    # - If agent speaks but still on same question (follow-up) → nudge immediately
                    # - Falls back to a 15s hard cap if agent never speaks
                    if answered_q in smart_skip_retriggered_for_question:
                        _speech_key_snapshot = last_agent_speech_key
                        for _tick in range(30):  # 30 × 0.5s = 15s hard cap
                            await asyncio.sleep(0.5)
                            if cleanup_started:
                                return
                            if not flow_state.allows_nudge(answered_q):
                                nudge_scheduled_for_question.discard(answered_q)
                                return
                            if current_question != answered_q:
                                logger.debug(f"[FlowGuard] SmartSkip transitioned Q{answered_q} — nudge not needed")
                                return
                            if last_agent_speech_key != _speech_key_snapshot:
                                # Agent spoke — give question detector 0.3s to process the speech
                                await asyncio.sleep(0.3)
                                if current_question != answered_q:
                                    return  # transitioned, done
                                if flow_state.follow_up_parent == answered_q:
                                    logger.info(
                                        f"[FlowGuard] SmartSkip retrigger for Q{answered_q} produced a blocking follow-up "
                                        "— deferring next-question nudge until follow-up resolution"
                                    )
                                    nudge_scheduled_for_question.discard(answered_q)
                                    return
                                # Agent spoke but stayed on same question — wait for
                                # the participant to reply before nudging. If they haven't
                                # replied within the grace window, suppress the nudge so the
                                # participant has time to answer the follow-up.
                                _user_ts_snapshot = last_user_speech_ts
                                _followup_wait_sec = _FOLLOWUP_RESPONSE_GRACE_SEC_DEFAULT
                                _followup_ticks = int(_followup_wait_sec / 0.5)
                                _followup_user_replied = False
                                for _fw in range(_followup_ticks):
                                    await asyncio.sleep(0.5)
                                    if cleanup_started or current_question != answered_q:
                                        return
                                    if flow_state.follow_up_parent == answered_q:
                                        logger.info(
                                            f"[FlowGuard] SmartSkip follow-up on Q{answered_q} still active "
                                            "— suppressing nudge"
                                        )
                                        nudge_scheduled_for_question.discard(answered_q)
                                        return
                                    if last_user_speech_ts > _user_ts_snapshot:
                                        logger.info(
                                            f"[FlowGuard] SmartSkip follow-up on Q{answered_q} got user reply; "
                                            "proceeding to nudge next question"
                                        )
                                        _followup_user_replied = True
                                        break  # exit _fw loop → fall through to nudge
                                if not _followup_user_replied:
                                    logger.info(
                                        f"[FlowGuard] SmartSkip follow-up grace elapsed for Q{answered_q} "
                                        f"({_followup_wait_sec:.1f}s) — suppressing nudge, waiting for user reply"
                                    )
                                    nudge_scheduled_for_question.discard(answered_q)
                                    return
                                logger.info(
                                    f"[FlowGuard] SmartSkip retrigger for Q{answered_q} produced a "
                                    f"follow-up after {(_tick + 1) * 0.5:.1f}s — proceeding with nudge"
                                )
                                break
                        else:
                            # Hard cap reached without agent speaking
                            if current_question != answered_q:
                                return
                            logger.info(f"[FlowGuard] SmartSkip retrigger for Q{answered_q} timed out (15s) — proceeding with nudge")
                    # Nudge the agent forward, then watch for the next speech event.
                    # If the agent still doesn't transition (asks a follow-up instead),
                    # fire another nudge cycle — up to _MAX_NUDGE_CYCLES total.
                    _MAX_NUDGE_CYCLES = 3
                    for _cycle in range(_MAX_NUDGE_CYCLES):
                        # Don't nudge immediately after user speech; allow natural pauses
                        # so participants can finish multi-part answers without being cut off.
                        while True:
                            _since_user = time.monotonic() - last_user_speech_ts
                            _remaining_silence = _POST_ANSWER_MIN_SILENCE_SEC_DEFAULT - _since_user
                            if _remaining_silence <= 0:
                                break
                            if cleanup_started or current_question != answered_q:
                                return
                            if not flow_state.allows_nudge(answered_q):
                                nudge_scheduled_for_question.discard(answered_q)
                                return
                            if all_questions_done_event.is_set():
                                return
                            logger.info(
                                f"[FlowGuard] Q{answered_q}: waiting for participant quiet window "
                                f"({_remaining_silence:.1f}s left) before nudging"
                            )
                            await asyncio.sleep(min(0.8, _remaining_silence))

                        if _cycle == 0:
                            # First nudge: poll for agent speech instead of a fixed sleep.
                            # A fixed short sleep (1.8s) fires while the agent is mid-sentence
                            # on a natural transition → cancels it mid-word → participant hears
                            # two partial questions back-to-back.
                            # Instead: wait until the agent either commits speech or times out.
                            _pre_nudge_speech_key = last_agent_speech_key
                            _max_ticks = max(2, int(round(_NEXT_QUESTION_NUDGE_SEC_DEFAULT / 0.5)))
                            for _tick in range(_max_ticks):
                                await asyncio.sleep(0.5)
                                if cleanup_started or current_question != answered_q:
                                    return  # Naturally transitioned — done
                                if not flow_state.allows_nudge(answered_q):
                                    nudge_scheduled_for_question.discard(answered_q)
                                    return
                                if all_questions_done_event.is_set():
                                    return  # Interview complete — no nudge needed
                                if last_agent_speech_key != _pre_nudge_speech_key:
                                    # Agent committed new speech — give question-detector 0.6s
                                    await asyncio.sleep(0.6)
                                    if cleanup_started or current_question != answered_q:
                                        return  # Speech was Q3 → tracker updated → done
                                    if flow_state.follow_up_parent == answered_q:
                                        logger.info(
                                            f"[FlowGuard] Q{answered_q}: blocking follow-up detected after nudge "
                                            "— deferring until participant responds"
                                        )
                                        nudge_scheduled_for_question.discard(answered_q)
                                        return
                                    # Agent spoke but stayed on same question (follow-up).
                                    # Wait for the participant to reply before nudging — if they
                                    # haven't replied within the grace window the agent will handle
                                    # the silence naturally; we must NOT cut in while they are
                                    # thinking.
                                    _user_ts_snapshot = last_user_speech_ts
                                    _followup_wait_sec = _FOLLOWUP_RESPONSE_GRACE_SEC_DEFAULT
                                    _followup_user_replied = False
                                    for _fw in range(int(_followup_wait_sec / 0.5)):
                                        await asyncio.sleep(0.5)
                                        if cleanup_started or current_question != answered_q:
                                            return
                                        if flow_state.follow_up_parent == answered_q:
                                            logger.info(
                                                f"[FlowGuard] Q{answered_q}: follow-up still active after nudge "
                                                "— suppressing further nudges"
                                            )
                                            nudge_scheduled_for_question.discard(answered_q)
                                            return
                                        if last_user_speech_ts > _user_ts_snapshot:
                                            logger.info(
                                                f"[FlowGuard] Q{answered_q}: follow-up got user reply; "
                                                "proceeding to nudge next question"
                                            )
                                            _followup_user_replied = True
                                            break  # exit _fw loop → fall through to nudge
                                    if not _followup_user_replied:
                                        # Grace window elapsed but participant hasn't replied yet.
                                        # Don't nudge — the agent or VAD will handle the silence.
                                        logger.info(
                                            f"[FlowGuard] Q{answered_q}: follow-up grace elapsed with no user "
                                            f"reply ({_followup_wait_sec:.1f}s) — suppressing nudge"
                                        )
                                        nudge_scheduled_for_question.discard(answered_q)
                                        return
                                    logger.info(
                                        f"[FlowGuard] Q{answered_q}: agent spoke but stayed "
                                        f"on same question after {(_tick+1)*0.5:.1f}s — nudging"
                                    )
                                    break
                            else:
                                # Timed out — agent never spoke, clearly stuck
                                logger.info(
                                    f"[FlowGuard] Q{answered_q}: agent silent for "
                                    f"{_max_ticks*0.5:.1f}s — nudging"
                                )
                        else:
                            # Cycles 2/3: agent already got a nudge and responded; short delay
                            await asyncio.sleep(2.0)
                        if cleanup_started or current_question != answered_q:
                            return
                        if not flow_state.allows_nudge(answered_q):
                            nudge_scheduled_for_question.discard(answered_q)
                            return
                        if answered_q not in questions_with_user_response:
                            return
                        if all_questions_done_event.is_set():
                            return  # All questions covered — interview ending, nudge not needed

                        _total_q = len(questions) + len(orchestrator.get_dynamic_questions())
                        _branch_skipped = orchestrator.get_questions_to_skip()
                        _next_q = answered_q + 1
                        # Advance past branch-skipped and smart-skipped questions
                        while _next_q <= _total_q and (
                            _next_q in _branch_skipped or _next_q in questions_answered_by_user
                        ):
                            _next_q += 1
                        if _next_q > _total_q:
                            return  # All remaining questions skipped — nothing to nudge

                        # Avoid cutting off active/just-finished agent speech.
                        # If the model has spoken very recently, let that turn finish
                        # and allow question detection to settle before forcing a nudge.
                        _idle_for = time.monotonic() - last_agent_speech_ts
                        if _idle_for < 1.2:
                            logger.info(
                                f"[FlowGuard] Deferring nudge for Q{answered_q}; "
                                f"agent spoke {_idle_for:.2f}s ago"
                            )
                            await asyncio.sleep(0.8)
                            continue

                        # Build instruction including the actual question text so the LLM
                        # knows exactly which question to ask (prevents out-of-order asks)
                        if _next_q <= len(questions):
                            _q_text = questions[_next_q - 1].get('question', f'Question {_next_q}')
                        else:
                            _dq_map = {
                                dq.get('_dynamic_index'): dq.get('question', '')
                                for dq in orchestrator.get_dynamic_questions()
                            }
                            _q_text = _dq_map.get(_next_q) or f'Question {_next_q}'

                        logger.info(
                            f"[FlowGuard] Q{answered_q} answered, no transition yet "
                            f"(cycle {_cycle + 1}/{_MAX_NUDGE_CYCLES}); nudging to ask Q{_next_q}"
                        )
                        flow_state.begin_transition()
                        _combined_instructions = await _push_llm_instructions()
                        _extra = (
                            "\n\n## CRITICAL — override all other instructions\n"
                            f"Q{answered_q} is complete. "
                            "Do NOT add any acknowledgment before the next question. "
                            f"Do NOT add extra commentary and do NOT reference details from Q{answered_q}. "
                            "Do NOT mention skipped questions, covered questions, internal flow control, or question numbers aloud. "
                            f"Immediately ask the next question in the same turn. "
                            f"Ask Q{_next_q} immediately:\n"
                            f"\"{_q_text[:120]}\""
                        )

                        if not (realtime_model and len(getattr(realtime_model, 'sessions', [])) > 0):
                            return
                        _session = realtime_model.sessions[0]
                        if _cycle < _MAX_NUDGE_CYCLES - 1:
                            _create_result = _session.response.create(
                                on_duplicate="cancel_new",
                                instructions=_combined_instructions + _extra,
                            )
                        else:
                            # Final cycle: hard override — cancel whatever is playing and force next question
                            await _cancel_active_agent_response(
                                f"flowguard_final_q{answered_q}",
                                interrupt_agent=False,  # Do not cut off audio
                                settle_sec=0.2,
                            )
                            _create_result = _session.response.create(
                                on_duplicate="cancel_existing",
                                instructions=_combined_instructions + _extra,
                            )
                        if inspect.isawaitable(_create_result):
                            _create_result = await _create_result
                        if _create_result is False:
                            # Active response blocked the nudge. Cancel it and force through
                            # rather than just deferring — deferring loses the cycle entirely.
                            logger.info(
                                f"[FlowGuard] Nudge cycle {_cycle + 1} blocked (active response) "
                                f"— cancelling active response and forcing nudge"
                            )
                            await _cancel_active_agent_response(
                                f"flowguard_unblock_q{answered_q}_c{_cycle}",
                                interrupt_agent=False,
                                settle_sec=0.2,
                            )
                            _create_result = _session.response.create(
                                on_duplicate="cancel_existing",
                                instructions=_combined_instructions + _extra,
                            )
                            if inspect.isawaitable(_create_result):
                                _create_result = await _create_result
                            if _create_result is False:
                                logger.info(f"[FlowGuard] Nudge cycle {_cycle + 1} still blocked after cancel — moving to next cycle")
                                continue
                        logger.info(f"[FlowGuard] Nudge cycle {_cycle + 1} accepted for Q{answered_q}")

                        # Wait for the agent's next speech event to see if it transitioned
                        _speech_key = last_agent_speech_key
                        for _tick in range(30):  # up to 15s
                            await asyncio.sleep(0.5)
                            if cleanup_started or current_question != answered_q:
                                return  # Transitioned — done
                            if last_agent_speech_key != _speech_key:
                                await asyncio.sleep(0.3)
                                if current_question != answered_q:
                                    return  # Transitioned after speech
                                # Agent spoke a follow-up instead of transitioning — escalate to next cycle
                                logger.info(
                                    f"[FlowGuard] Agent still on Q{answered_q} after nudge cycle {_cycle + 1} "
                                    f"— escalating to next nudge cycle"
                                )
                                break
                        # If no speech arrived within 15s, loop to next cycle anyway
                    logger.warning(f"[FlowGuard] Gave up nudging Q{answered_q} after {_MAX_NUDGE_CYCLES} cycles")
                except Exception as _nudge_exc:
                    logger.warning(f"[FlowGuard] Failed to nudge next question: {_nudge_exc}")

            try:
                # If the engine init background task is still running when the first
                # user utterance arrives, orchestrator._initialized is still False and
                # on_user_speech() silently returns []. Wait briefly so the first
                # utterance is not silently dropped. Cap at 5s to avoid blocking.
                if engine_init_task is not None and not engine_init_task.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(engine_init_task), timeout=5.0)
                    except (asyncio.TimeoutError, Exception) as _init_wait_exc:
                        logger.warning(
                            f"[Engines] Init not ready in time — this utterance may be missed: {_init_wait_exc}"
                        )

                if interview_context and _current_q_snapshot is not None:
                    async with interview_context._lock:
                        interview_context.current_question_index = _current_q_snapshot
                engine_results = await orchestrator.on_user_speech(user_text)
                _memory_payload = None
                for r in engine_results:
                    if r.success and not r.data.get("skipped"):
                        logger.info(f"[Engines] {r.engine_name}: {r.data}")
                        if r.engine_name == "memory":
                            _memory_payload = r.data
                        if r.engine_name == "sentiment":
                            q_idx = r.data.get("question_index", "?")
                            score = r.data.get("score", 0.0)
                            label = r.data.get("label", "unknown")
                            confidence = r.data.get("confidence", 0.0)
                            fallback = " [fallback]" if r.data.get("used_fallback") else ""
                            logger.info(
                                f"[Sentiment] Q{q_idx} response scored: "
                                f"{score:+.2f} ({label}, confidence={confidence:.0%}){fallback}"
                            )

                # Mark the current question as answered only when the response is meaningful.
                if _current_q_snapshot is not None:
                    _completeness = 0.0
                    _word_count = 0
                    if isinstance(_memory_payload, dict):
                        try:
                            _completeness = float(_memory_payload.get("completeness_score", 0.0) or 0.0)
                        except (TypeError, ValueError):
                            _completeness = 0.0
                        try:
                            _word_count = int(_memory_payload.get("answer_word_count", 0) or 0)
                        except (TypeError, ValueError):
                            _word_count = 0

                    _meaningful = (
                        _completeness >= _ANSWER_COMPLETENESS_MIN_DEFAULT
                        and _word_count >= _ANSWER_MIN_WORDS_DEFAULT
                        and not _is_low_content_ack(_stripped_user_text)
                    ) or (
                        _word_count >= 1
                        and _is_direct_short_answer(_stripped_user_text)
                    )

                    _follow_up_response_meaningful = (
                        _word_count >= 1  # memory engine must confirm at least one real word
                        and not _is_low_content_ack(_stripped_user_text)
                        and (
                            _word_count >= 3
                            or _completeness >= 0.18
                            or len(_stripped_user_text) >= 15  # raise char bar; 8 chars let 2-word fillers through
                            or _is_direct_short_answer(_stripped_user_text)
                        )
                    )

                    if _meaningful:
                        _had_meaningful_answer = _current_q_snapshot in questions_with_user_response
                        questions_with_user_response.add(_current_q_snapshot)
                        flow_state.begin_response_evaluation()
                        _resolved_follow_up = False
                        if flow_state.follow_up_parent == _current_q_snapshot:
                            _resolved_follow_up = flow_state.resolve_follow_up(_stripped_user_text)
                            nudge_scheduled_for_question.discard(_current_q_snapshot)
                        logger.info(
                            f"[QuestionTracker] Question {_current_q_snapshot} received meaningful participant response "
                            f"(completeness={_completeness:.3f}, words={_word_count})"
                        )
                        if _resolved_follow_up:
                            logger.info(
                                f"[QuestionTracker] Follow-up for Q{_current_q_snapshot} resolved by participant response"
                            )
                        await _push_llm_instructions()
                        _signal_all_questions_done_if_complete()
                        # If the model stays in acknowledgment mode instead of asking the
                        # next question, nudge once for this answered question.
                        if (
                            flow_state.allows_nudge(_current_q_snapshot)
                            and _current_q_snapshot not in nudge_scheduled_for_question
                        ):
                            nudge_scheduled_for_question.add(_current_q_snapshot)
                            _create_owned_task(
                                _nudge_next_question_if_stuck(_current_q_snapshot),
                                name=f"nudge_q{_current_q_snapshot}",
                            )
                        elif (
                            _had_meaningful_answer
                            and flow_state.follow_up_parent == _current_q_snapshot
                        ):
                            logger.info(
                                f"[FlowGuard] Q{_current_q_snapshot}: follow-up still active after participant reply; next-question nudge suppressed"
                            )
                    elif (
                        flow_state.follow_up_parent == _current_q_snapshot
                        and _follow_up_response_meaningful
                    ):
                        flow_state.begin_response_evaluation()
                        _resolved_follow_up = flow_state.resolve_follow_up(_stripped_user_text)
                        nudge_scheduled_for_question.discard(_current_q_snapshot)
                        await _push_llm_instructions()
                        logger.info(
                            f"[QuestionTracker] Follow-up for Q{_current_q_snapshot} resolved by lighter-weight participant response "
                            f"(completeness={_completeness:.3f}, words={_word_count})"
                        )
                        if (
                            _current_q_snapshot in questions_with_user_response
                            and flow_state.allows_nudge(_current_q_snapshot)
                            and _current_q_snapshot not in nudge_scheduled_for_question
                        ):
                            nudge_scheduled_for_question.add(_current_q_snapshot)
                            _create_owned_task(
                                _nudge_next_question_if_stuck(_current_q_snapshot),
                                name=f"nudge_q{_current_q_snapshot}",
                            )
                    else:
                        logger.info(
                            f"[QuestionTracker] Not counting response as answer for Q{_current_q_snapshot} "
                            f"(completeness={_completeness:.3f}, words={_word_count}, "
                            f"min_words={_ANSWER_MIN_WORDS_DEFAULT})"
                        )
            except Exception as e:
                logger.warning(f"[Engines] Error processing user speech: {e}")

        # engine_task is captured by the _detect_answered_questions closure below.
        # Initialise to None so the closure sees a defined variable even if task
        # creation fails in the except branch.
        engine_task = None
        try:
            engine_task = _create_owned_task(
                _run_engines_on_user_speech(),
                name="run_engines_on_user_speech",
            )
        except Exception as e:
            logger.error(f"[Engines] Failed to create engine task: {e}")

        # ── Task 2: Smart Skip — detect pre-answered future questions ──────────
        if not _SMART_SKIP_ENABLED_DEFAULT:
            logger.info("[SmartSkip] Disabled via SMART_SKIP_ENABLED=false")
            return

        async def _detect_answered_questions():
            """Check if user's response implicitly answers any upcoming questions."""
            nonlocal questions_answered_by_user, matcher, _skip_ctx_string, smart_skip_retriggered_for_question
            try:
                logger.info(f"[SmartSkip] Detection task started for Q{_current_q_snapshot} utterance ({len(user_text)} chars)")
                # Check matcher readiness WITHOUT blocking — just snapshot current state.
                # Waiting here delays LLM detection past the point where the agent has
                # already started speaking, causing the mid-sentence cut-off bug.
                _matcher_ready = False
                if matcher_future is not None:
                    if matcher_future.done():
                        if not (matcher_future.cancelled() or matcher_future.exception()):
                            _matcher_ready = True
                        else:
                            logger.info("[SmartSkip] Matcher previously failed — embedding fallback disabled")
                    else:
                        logger.info("[SmartSkip] Matcher not ready yet — embedding fallback skipped this turn")
                elif matcher is not None:
                    _matcher_ready = True

                # Do NOT wait for the engine task before running skip detection.
                # Sentiment and skip detection run in parallel; we only wait for
                # sentiment later if we actually need it for attribution.
                # Trade-off: same-turn branching updates and dynamic questions added
                # by the engine task on THIS utterance may not yet be in
                # orchestrator.get_questions_to_skip(), so they won't appear in the
                # exclusion set. This is acceptable — they'll be excluded on the
                # next utterance, and the LLM prompt already carries the branch context.
                # Use the snapshot exclusion set (captured synchronously before any awaits).
                exclude_from_detection = _exclude_snapshot | orchestrator.get_questions_to_skip()

                from os import getenv

                # Build the list of upcoming questions (not yet asked/answered/skipped)
                upcoming_qs = [
                    (i + 1, questions[i].get('question', f'Question {i + 1}'))
                    for i in range(len(questions))
                    if (i + 1) not in exclude_from_detection
                    and (i + 1) != _current_q_snapshot
                ]

                # Include dynamic/branching questions inserted by the orchestrator
                _dynamic_qs = orchestrator.get_dynamic_questions() if orchestrator else []
                for dq in _dynamic_qs:
                    dq_idx = dq.get('_dynamic_index') or dq.get('index') or dq.get('question_index')
                    dq_text = dq.get('question', '')
                    if dq_idx and dq_idx not in exclude_from_detection and dq_idx != _current_q_snapshot and dq_text:
                        upcoming_qs.append((dq_idx, dq_text))
                _upcoming_q_lookup = {q_idx: q_text for q_idx, q_text in upcoming_qs}

                if not upcoming_qs:
                    logger.info("[SmartSkip] No upcoming questions to check — all already asked/skipped")

                newly_answered = set()
                _rule_answered: set[int] = set()
                _llm_answered: set[int] = set()
                _embedding_answered: set[int] = set()

                # ── Deterministic rule: rating already provided with rationale ───
                # If user already gave a numeric rating and reason, mark upcoming
                # rating-style questions as pre-answered to avoid repeated asks.
                if upcoming_qs and _has_rating_and_reason(user_text):
                    _rule_answered = {
                        q_idx
                        for q_idx, q_text in upcoming_qs
                        if _is_rating_style_question(q_text)
                    }
                    if _rule_answered:
                        logger.info(
                            f"[SmartSkip] Rule detected pre-answered rating questions: {sorted(_rule_answered)}"
                        )

                # ── Primary: LLM detection ──────────────────────────────
                if upcoming_qs and not newly_answered:
                    _llm_client = _get_shared_openai_client()
                    if _llm_client is None:
                        logger.info("[SmartSkip] LLM client not available (no OPENAI_API_KEY) — using embedding only")
                    _llm_result = await _llm_detect_answered_questions(user_text, upcoming_qs, _llm_client)
                    if _llm_result:
                        _llm_answered = set(_llm_result)
                        logger.info(f"[SmartSkip] LLM detected pre-answered questions: {sorted(_llm_answered)}")

                # ── Fallback: embedding similarity ──────────────────────
                if _matcher_ready and matcher is not None and hasattr(matcher, 'detect_answered_questions'):
                    try:
                        smart_skip_threshold = float(getenv('SMART_SKIP_THRESHOLD', str(_SMART_SKIP_THRESHOLD_DEFAULT)))
                    except (ValueError, TypeError):
                        smart_skip_threshold = _SMART_SKIP_THRESHOLD_DEFAULT
                    smart_skip_threshold = adaptive_smart_skip_threshold(smart_skip_threshold, user_text)
                    _emb_result = matcher.detect_answered_questions(
                        user_text,
                        exclude_indices=exclude_from_detection,
                        threshold=smart_skip_threshold,
                    )
                    if inspect.isawaitable(_emb_result):
                        _emb_result = await _emb_result
                    if _emb_result:
                        _embedding_answered = set(_emb_result)
                        _embedding_answered.discard(_current_q_snapshot)
                        _embedding_answered, _embedding_rejected = filter_embedding_skip_candidates(
                            user_text=user_text,
                            embedding_answered=_embedding_answered,
                            question_lookup=_upcoming_q_lookup,
                        )
                        if _embedding_rejected:
                            logger.info(
                                "[SmartSkip] Rejected embedding-only skip candidates lacking intent cues: "
                                f"{sorted(_embedding_rejected)}"
                            )
                        if _embedding_answered:
                            logger.info(f"[SmartSkip] Embedding detected pre-answered questions: {sorted(_embedding_answered)}")
                    if not _embedding_answered and not _llm_answered and not _rule_answered:
                        logger.info(
                            f"[SmartSkip] No pre-answered questions detected "
                            f"(LLM + embedding, threshold={smart_skip_threshold:.2f})"
                        )

                _fusion = fuse_smart_skip_signals(
                    user_text=user_text,
                    rule_answered=_rule_answered,
                    llm_answered=_llm_answered,
                    embedding_answered=_embedding_answered,
                    base_threshold=_SMART_SKIP_THRESHOLD_DEFAULT,
                )
                newly_answered = set(_fusion.accepted)
                if _fusion.llm_only_rejected:
                    logger.info(
                        f"[SmartSkip] Rejected llm-only skip candidates on weak signal "
                        f"(signal={_fusion.signal_strength:.2f}): {sorted(_fusion.llm_only_rejected)}"
                    )

                # Discard the question that was active when the user spoke (snapshot),
                # NOT current_question which may have advanced.
                newly_answered.discard(_current_q_snapshot)

                if newly_answered:
                    questions_answered_by_user.update(newly_answered)
                    logger.info(f"[SmartSkip] User pre-answered questions: {sorted(newly_answered)}")
                    logger.info(f"[SmartSkip] Total to skip: {sorted(questions_answered_by_user)}")
                    _signal_all_questions_done_if_complete()

                    # ── Interrupt (cancel response generation) without cutting audio ──
                    # Do NOT call multimodal_agent.interrupt() – that cuts off the agent mid‑sentence.
                    # Instead, cancel the pending response generation, letting the already‑queued audio play.
                    if multimodal_agent is not None and not cleanup_started and not flow_state.is_terminal:
                        try:
                            # Cancel any ongoing response generation without interrupting playback
                            if realtime_model and len(getattr(realtime_model, 'sessions', [])) > 0:
                                session = realtime_model.sessions[0]
                                if hasattr(session, "response") and hasattr(session.response, "cancel"):
                                    cancel_result = session.response.cancel()
                                    if inspect.isawaitable(cancel_result):
                                        await cancel_result
                                    logger.info("[SmartSkip] Response generation cancelled (audio not interrupted)")
                            else:
                                # Fallback to interrupt if response.cancel is not available
                                multimodal_agent.interrupt()
                                logger.info("[SmartSkip] Agent interrupted (fallback)")
                        except Exception as _intr_exc:
                            logger.warning(f"[SmartSkip] Cancel failed: {_intr_exc}")

                    # ── Attribute sentiment to smart-skipped questions ───────────
                    # Wait for the sentiment engine task NOW — the agent is already
                    # stopped so this 2s window no longer delays the cut-off.
                    if engine_task is not None:
                        try:
                            _wait_raw = os.getenv("SMART_SKIP_ENGINE_WAIT_SEC", str(_SMART_SKIP_ENGINE_WAIT_SEC_DEFAULT)).strip()
                            try:
                                _engine_wait_sec = max(0.0, min(3.0, float(_wait_raw)))
                            except ValueError:
                                _engine_wait_sec = _SMART_SKIP_ENGINE_WAIT_SEC_DEFAULT

                            if _engine_wait_sec <= 0:
                                raise asyncio.TimeoutError()

                            await asyncio.wait_for(asyncio.shield(engine_task), timeout=_engine_wait_sec)
                        except (asyncio.TimeoutError, Exception):
                            logger.debug("[SmartSkip] Sentiment wait timed out — attribution may use stale data")

                    if interview_context:
                        import copy as _copy
                        async with interview_context._lock:
                            _latest = next(
                                (s for s in reversed(interview_context.sentiment_history)
                                 if s.question_index == _current_q_snapshot),
                                None,
                            )
                            if _latest is None:
                                logger.info(
                                    f"[SmartSkip] No confirmed sentiment for Q{_current_q_snapshot} — "
                                    "skipped questions will not inherit sentiment"
                                )
                            if _latest is not None:
                                for _skip_q in newly_answered:
                                    _skipped_result = _copy.copy(_latest)
                                    _skipped_result.question_index = _skip_q
                                    interview_context.sentiment_history.append(_skipped_result)
                                    if _skip_q not in interview_context.question_sentiments:
                                        interview_context.question_sentiments[_skip_q] = []
                                    interview_context.question_sentiments[_skip_q].append(_skipped_result)
                                    logger.info(
                                        f"[SmartSkip] Attributed sentiment "
                                        f"{_latest.score:+.2f} ({_latest.label.value}) to skipped Q{_skip_q}"
                                    )

                    # Sync to shared context so engines and orchestrator can see them
                    if interview_context:
                        async with interview_context._lock:
                            interview_context.questions_skipped_by_user.update(newly_answered)

                    # Re-evaluate branching once SmartSkip has updated shared context so
                    # smart-skip-aware rules can fire on this same utterance.
                    try:
                        _branch_engine = orchestrator.get_engine("branching")
                        if _branch_engine is not None and interview_context is not None:
                            _branch_result = await _branch_engine.process_user_speech(user_text, interview_context)
                            if _branch_result.success and not _branch_result.data.get("skipped"):
                                logger.info(f"[SmartSkip] Post-skip branching: {_branch_result.data}")
                                await tracker.send_tracking_event({
                                    "type": "engine_branching_update",
                                    "engine": "branching",
                                    "data": {
                                        k: v for k, v in _branch_result.data.items()
                                        if not isinstance(v, str) or len(v) <= 100
                                    },
                                    "timestamp": time.time(),
                                    "processing_time_ms": _branch_result.processing_time_ms,
                                })
                    except Exception as _branch_recheck_exc:
                        logger.warning(f"[SmartSkip] Post-skip branching evaluation failed: {_branch_recheck_exc}")

                    # Build dynamic question text map for lookups below (indices > len(questions))
                    _dq_text_map = {
                        dq.get('_dynamic_index'): dq.get('question', '')
                        for dq in (orchestrator.get_dynamic_questions() if orchestrator else [])
                    }

                    # ── Hard "NEVER ASK" block (placed at the front of instructions) ──
                    # Build a persistent, top‑level rule that the LLM must obey.
                    hard_skip_lines = [
                        "\n\n---\n## ABSOLUTE RULE — DO NOT ASK THESE QUESTIONS",
                        "The participant has already answered the following question(s) in an earlier response.",
                        "You MUST skip them completely. Do not mention them, do not ask them, do not paraphrase them.",
                    ]
                    for q_idx in sorted(newly_answered):
                        if q_idx <= len(questions):
                            q_text = questions[q_idx - 1].get('question', f'Question {q_idx}')
                        else:
                            q_text = _dq_text_map.get(q_idx) or f'Question {q_idx}'
                        hard_skip_lines.append(f"- Q{q_idx}: {q_text[:80]}")
                    hard_skip_lines.append("---\n")
                    new_skip_block = "\n".join(hard_skip_lines)

                    async with _skip_ctx_lock:
                        # Remove any existing skip block for the same questions to avoid duplication
                        for q_idx in newly_answered:
                            _skip_ctx_string = re.sub(
                                rf"## ABSOLUTE RULE.*?Q{q_idx}.*?\n---",
                                "",
                                _skip_ctx_string,
                                flags=re.DOTALL,
                            )
                        # Insert the new block at the very beginning
                        _skip_ctx_string = new_skip_block + _skip_ctx_string
                        # Keep size under limit (truncate from the end if needed)
                        if len(_skip_ctx_string) > _MAX_SKIP_CTX_CHARS:
                            _skip_ctx_string = _skip_ctx_string[:_MAX_SKIP_CTX_CHARS]

                    # One-shot "NEXT question" directive — appended only to the retrigger
                    # response.create() call, not to the persistent _skip_ctx_string, so it
                    # cannot become stale. Prevents the LLM from jumping over Q2/Q3 when told
                    # to skip Q4.
                    _all_skip_now = questions_answered_by_user | orchestrator.get_questions_to_skip()
                    _next_q_after_skip = (_current_q_snapshot or 0) + 1
                    while _next_q_after_skip in _all_skip_now:
                        _next_q_after_skip += 1
                    _next_total = len(questions) + len(orchestrator.get_dynamic_questions())
                    _next_q_directive = ""
                    if _next_q_after_skip <= _next_total:
                        if _next_q_after_skip <= len(questions):
                            _next_q_text = questions[_next_q_after_skip - 1].get('question', f'Question {_next_q_after_skip}')
                        else:
                            _next_q_text = _dq_text_map.get(_next_q_after_skip) or f'Question {_next_q_after_skip}'
                        _next_q_directive = (
                            f"\n\nIMPORTANT: The NEXT question you must ask is Q{_next_q_after_skip}:\n"
                            f'  "{_next_q_text[:120]}"\n'
                            f"Do NOT add any acknowledgment first. "
                            f"Ask Q{_next_q_after_skip} immediately in the same turn. "
                            f"Do NOT add extra transition commentary. "
                            f"Do NOT mention skipped questions, covered questions, or question numbers aloud. "
                            f"Do NOT jump to any later question."
                        )

                    _retrigger_instructions = await _push_llm_instructions()
                    if _next_q_directive:
                        _retrigger_instructions = _retrigger_instructions + _next_q_directive

                    # Retrigger agent reply — pass skip instructions DIRECTLY into the
                    # response.create() call so they apply to THIS response immediately,
                    # not just future ones.  session_update only updates the session-level
                    # default which may arrive after the response.create on the server.
                    if multimodal_agent is not None and not cleanup_started and not flow_state.is_terminal:
                        try:
                            # Cancel any ongoing response (again, without cutting audio)
                            await _cancel_active_agent_response(
                                f"smart_skip_q{_current_q_snapshot or 'unknown'}",
                                interrupt_agent=False,
                                settle_sec=0.6,
                            )
                            _rt_session = (
                                realtime_model.sessions[0]
                                if len(getattr(realtime_model, 'sessions', [])) > 0
                                else None
                            )
                            if _rt_session is not None:
                                _create_result = _rt_session.response.create(
                                    on_duplicate="cancel_new",
                                    instructions=_retrigger_instructions,
                                )
                                if inspect.isawaitable(_create_result):
                                    _create_result = await _create_result
                                if _create_result is False:
                                    logger.info(
                                        "[SmartSkip] Retrigger skipped (active response in progress)"
                                    )
                                else:
                                    logger.info("[SmartSkip] Retriggered agent reply with skip instructions embedded in response")
                                    # Mark this question so FlowGuard does not fire a competing nudge
                                    if _current_q_snapshot is not None:
                                        smart_skip_retriggered_for_question.add(_current_q_snapshot)
                            else:
                                multimodal_agent.generate_reply(on_duplicate="cancel_new")
                                logger.info("[SmartSkip] Retriggered agent reply (no session for embedded instructions)")
                                if _current_q_snapshot is not None:
                                    smart_skip_retriggered_for_question.add(_current_q_snapshot)
                        except Exception as _intr_exc:
                            logger.warning(f"[SmartSkip] Retrigger failed: {_intr_exc}")

                    await tracker.send_tracking_event({
                        "type": "smart_skip_detected",
                        "participantId": tracker.anonymous_id,
                        "questionsAnswered": sorted(newly_answered),
                        "totalSkipped": len(questions_answered_by_user),
                        "timestamp": datetime.now().isoformat(),
                    })

            except Exception as e:
                import traceback as _tb
                logger.warning(f"[SmartSkip] Error in detection task: {e}\n{_tb.format_exc()}")

        try:
            _create_owned_task(
                _detect_answered_questions(),
                name="detect_answered_questions",
            )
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
            def _schedule_cleanup():
                _t = _create_owned_task(
                    cleanup_agent_and_connections(reason=f"signal:{signum}"),
                    name=f"cleanup_signal_{signum}",
                )
                if _t is not None:
                    _t.add_done_callback(lambda t: (
                        logger.warning(f"[Cleanup] Signal-triggered cleanup failed: {t.exception()}")
                        if not t.cancelled() and t.exception() else None
                    ))
            loop.call_soon_threadsafe(_schedule_cleanup)
    
    # Comprehensive cleanup function
    async def cleanup_agent_and_connections(*, reason: str = "unspecified"):
        """Centralized cleanup function for all resources"""
        nonlocal cleanup_done, cleanup_started, cleanup_reason, multimodal_agent, realtime_model, retry_handler, background_tasks
        
        async with cleanup_lock:
            if cleanup_done:
                logger.info(
                    f"[Cleanup] Already cleaned up, skipping "
                    f"(requested_reason={reason}, original_reason={cleanup_reason})"
                )
                return
            
            cleanup_started = True  # Stop accepting events immediately
            cleanup_done = True
            cleanup_reason = reason
            flow_state.begin_cleanup()
            owned_tasks.close()
            logger.info(f"[Cleanup] Starting comprehensive cleanup sequence (reason={cleanup_reason})")
            # Silence the LiveKit realtime logger before we start tearing down the
            # WebSocket. When the room disconnects, OpenAI's S2S connection closes and
            # LiveKit logs "OpenAI S2S connection closed unexpectedly" as ERROR on every
            # interview. It is expected at shutdown and adds no actionable information.
            logging.getLogger("livekit.plugins.openai.realtime").setLevel(logging.CRITICAL)
            
            try:
                # Step 0: Stop new callbacks/replies immediately.
                if retry_handler:
                    try:
                        logger.info("[Cleanup] Removing OpenAI retry handler")
                        logging.getLogger('livekit.plugins.openai.realtime').removeHandler(retry_handler)
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error removing retry handler: {e}")

                if multimodal_agent:
                    try:
                        logger.info("[Cleanup] Removing agent event handlers")
                        multimodal_agent.off("agent_speech_committed", on_agent_speech_committed)
                        multimodal_agent.off("agent_speech_interrupted", on_agent_speech_interrupted)
                        multimodal_agent.off("user_speech_committed", on_user_speech_committed)
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error removing event handlers: {e}")

                if realtime_model and len(getattr(realtime_model, "sessions", [])) > 0:
                    try:
                        _cleanup_session = realtime_model.sessions[0]
                        if hasattr(_cleanup_session, "response") and hasattr(_cleanup_session.response, "cancel"):
                            _cleanup_session.response.cancel()
                    except Exception as _cancel_exc:
                        logger.debug(f"[Cleanup] Response cancel failed (non-fatal): {_cancel_exc}")

                if multimodal_agent:
                    try:
                        multimodal_agent.interrupt()
                    except Exception as _interrupt_exc:
                        logger.debug(f"[Cleanup] Agent interrupt failed (non-fatal): {_interrupt_exc}")

                # Step 1: Finalize the last question's memory summary BEFORE cancelling
                # background tasks. The memory engine may be mid-flight processing this
                # utterance; cancelling tasks first would discard that work silently.
                try:
                    if current_question and current_question not in questions_completed:
                        _mem = orchestrator.get_engine("memory")
                        if _mem is not None and interview_context:
                            if current_question <= len(questions):
                                _last_q_text = questions[current_question - 1].get('question', '')
                            else:
                                _dq_map_final = {
                                    dq.get('_dynamic_index'): dq.get('question', '')
                                    for dq in orchestrator.get_dynamic_questions()
                                }
                                _last_q_text = _dq_map_final.get(current_question, '')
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

                # Step 2: Cancel and await our owned tasks so they do not get
                # destroyed while still pending during worker shutdown.
                if background_tasks:
                    logger.info(f"[Cleanup] Cancelling {len(background_tasks)} background tasks")
                await owned_tasks.cancel_and_wait(timeout=3.0)

                # Step 2.5: Close the semantic matcher to release embedding resources.
                # matcher_future is in background_tasks (cancelled above), but the
                # matcher object itself holds in-memory caches that need explicit release.
                try:
                    if matcher is not None and hasattr(matcher, 'close'):
                        _close_result = matcher.close()
                        if asyncio.iscoroutine(_close_result):
                            await _close_result
                        logger.info("[Cleanup] Semantic matcher closed")
                except Exception as _matcher_close_exc:
                    logger.warning(f"[Cleanup] Matcher close error: {_matcher_close_exc}")

                # Step 3: Persist sentiment report to DB (must run BEFORE engine shutdown
                # so the engines are still alive and can produce the report).
                try:
                    sentiment_report = orchestrator.get_sentiment_report()
                    if sentiment_report and sentiment_report.get("total_utterances_analyzed", 0) > 0:
                        # ── Log overall sentiment summary to console ──────────────
                        overall_score = sentiment_report.get("overall_score", 0.0)
                        total_utts = sentiment_report.get("total_utterances_analyzed", 0)
                        def _score_label(s: float) -> str:
                            if s > 0.5: return "Very Positive"
                            if s > 0.1: return "Positive"
                            if s >= -0.1: return "Neutral"
                            if s >= -0.5: return "Negative"
                            return "Very Negative"
                        logger.info("=" * 60)
                        logger.info("[Sentiment] ── INTERVIEW COMPLETE — SENTIMENT SUMMARY ──")
                        logger.info(f"[Sentiment] Overall Score : {overall_score:+.3f}  ({_score_label(overall_score)})")
                        logger.info(f"[Sentiment] Utterances   : {total_utts}")
                        per_q = sentiment_report.get("per_question", {})
                        for q_idx in sorted(per_q.keys()):
                            q_data = per_q[q_idx]
                            avg = q_data.get("avg_score", 0.0)
                            count = q_data.get("count", 0)
                            logger.info(f"[Sentiment]   Q{q_idx}: {avg:+.3f} ({_score_label(avg)})  [{count} utterance(s)]")
                        logger.info("=" * 60)
                        # ── Persist to DB ──────────────────────────────────────────
                        from supabase import create_async_client
                        _sb = await create_async_client(
                            os.environ["SUPABASE_URL"],
                            os.environ["SUPABASE_SERVICE_ROLE_KEY"],
                        )
                        try:
                            await persist_sentiment_report(
                                supabase=_sb,
                                participant_response_id=participant_id,
                                study_id=str(study.get('id', '')),
                                report=sentiment_report,
                            )
                            logger.info("[Cleanup] Sentiment report persisted to DB")
                            await persist_to_analysis_tables(
                                supabase=_sb,
                                participant_response_id=participant_id,
                                report=sentiment_report,
                                question_id_map=question_id_map,
                            )
                            logger.info("[Cleanup] Analysis tables populated with sentiment")
                        finally:
                            # Always close the async client to release its HTTP connection pool.
                            # The Supabase Python library uses .aclose() on some versions and
                            # .close() on others — try both gracefully.
                            try:
                                if hasattr(_sb, 'aclose'):
                                    await _sb.aclose()
                                elif hasattr(_sb, 'close'):
                                    await _sb.close()
                            except Exception as _close_exc:
                                logger.warning(f"[Cleanup] Failed to close Supabase async client: {_close_exc}")
                except Exception as e:
                    logger.warning(f"[Cleanup] Sentiment persistence error: {e}")

                # Step 4: Shut down modular engines gracefully before stopping the agent.
                # Engines flush final sentiment aggregates and release any open API connections.
                try:
                    logger.info("[Cleanup] Shutting down analysis engines")
                    await orchestrator.shutdown()
                except Exception as e:
                    logger.warning(f"[Cleanup] Engine shutdown error: {e}")

                # Step 5: Stop the MultimodalAgent cleanly so TTSSegmentsForwarder
                # unwinds before the realtime session closes.
                # Call aclose() FIRST — it propagates cancellation through the full
                # internal task tree (including TTSSegmentsForwarder._main_task) in
                # the correct order. Manually cancelling _main_atask before aclose()
                # cuts the cleanup chain short and leaves TTSSegmentsForwarder dangling,
                # which causes "coroutine ignored GeneratorExit" at process shutdown.
                if multimodal_agent:
                    try:
                        logger.info("[Cleanup] Stopping MultimodalAgent (aclose first)")
                        if hasattr(multimodal_agent, 'aclose'):
                            try:
                                await asyncio.wait_for(multimodal_agent.aclose(), timeout=3.0)
                                logger.info("[Cleanup] MultimodalAgent aclose completed")
                            except asyncio.TimeoutError:
                                logger.debug("[Cleanup] MultimodalAgent aclose timed out — cancelling remaining tasks")
                                # Fallback: manually cancel any tasks still alive after aclose timeout
                                for _attr in ('_main_atask', '_update_state_task', '_read_micro_atask'):
                                    _t = getattr(multimodal_agent, _attr, None)
                                    if _t is not None and asyncio.isfuture(_t) and not _t.done():
                                        _t.cancel()
                                        try:
                                            await asyncio.wait_for(_t, timeout=0.5)
                                        except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                                            pass
                                _playout_task = getattr(getattr(multimodal_agent, "_agent_playout", None), "_playout_atask", None)
                                if _playout_task is not None and asyncio.isfuture(_playout_task) and not _playout_task.done():
                                    _playout_task.cancel()
                                    try:
                                        await asyncio.wait_for(_playout_task, timeout=0.5)
                                    except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
                                        pass
                            except (ChanClosed, Exception) as _aclose_exc:
                                logger.debug(f"[Cleanup] MultimodalAgent aclose: {_aclose_exc}")
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error stopping agent: {e}")
                    finally:
                        multimodal_agent = None

                # Step 6: Close the realtime sessions using the library's supported
                # shutdown path instead of manually tearing down internals.
                if realtime_model:
                    try:
                        logger.info("[Cleanup] Closing OpenAI RealtimeModel sessions")
                        if hasattr(realtime_model, 'aclose'):
                            await realtime_model.aclose()
                        elif hasattr(realtime_model, 'close'):
                            await realtime_model.close()
                    except Exception as e:
                        logger.warning(f"[Cleanup] Error closing realtime model: {e}")
                    finally:
                        realtime_model = None
                
                # Step 6: Final state sync if tracker is available
                try:
                    await tracker.sync_state()
                except Exception as e:
                    logger.warning(f"[Cleanup] Error in final state sync: {e}")
                tracker.room_closed = True  # Block any further retries after sync completes

                flow_state.finish_cleanup()
                logger.info("[Cleanup] Cleanup sequence completed successfully")
                with _active_interviews_lock:
                    _active_interviews.discard(_interview_key)
                
            except Exception as e:
                logger.error(f"[Cleanup] Unexpected error during cleanup: {e}")
                with _active_interviews_lock:
                    _active_interviews.discard(_interview_key)
    
    # Register shutdown callback with context
    ctx.add_shutdown_callback(cleanup_agent_and_connections)
    
    # Register signal handlers only when running in the main thread.
    # In subprocess-based job executors (LiveKit default), signal.signal()
    # raises ValueError if called from a non-main thread.
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, handle_shutdown_signal)
        signal.signal(signal.SIGINT, handle_shutdown_signal)
    
    # Handle participant disconnection
    @ctx.room.on("participant_disconnected")
    def on_participant_disconnected(participant_obj: rtc.RemoteParticipant):
        """Handle participant disconnect events"""
        if participant_obj.identity == participant_id:
            logger.info(f"[Cleanup] Participant {participant_id} disconnected, triggering cleanup")
            _t = _create_owned_task(
                cleanup_agent_and_connections(reason="participant_disconnected"),
                name="cleanup_participant_disconnected",
            )
            if _t is not None:
                _t.add_done_callback(lambda t: logger.error(f"[Cleanup] participant_disconnected cleanup failed: {t.exception()}") if not t.cancelled() and t.exception() else None)

    # Handle room disconnection
    @ctx.room.on("disconnected")
    def on_room_disconnected():
        """Handle room disconnect events"""
        logger.info("[Cleanup] Room disconnected, triggering cleanup")
        # Mark tracker so pending send_tracking_event retries abort immediately
        # instead of waiting 1+2+4s of exponential backoff on a closed channel.
        tracker.room_closed = True
        _t = _create_owned_task(
            cleanup_agent_and_connections(reason="room_disconnected"),
            name="cleanup_room_disconnected",
        )
        if _t is not None:
            _t.add_done_callback(lambda t: logger.error(f"[Cleanup] room_disconnected cleanup failed: {t.exception()}") if not t.cancelled() and t.exception() else None)
    
    # Start matcher BEFORE registering event handlers so handlers always see a valid
    # (possibly pending) future. If handlers are registered first, an early speech event
    # that arrives before matcher_future is assigned would see matcher_future=None
    # and silently skip Smart Skip for that utterance.
    logger.info("[QuestionTracker] Starting background matcher initialization")
    matcher_future = _create_owned_task(
        initialize_matcher_async(),
        name="initialize_matcher_async",
    )

    # Declare events BEFORE registering handlers so handlers can always set them
    # without a NameError window, even if the agent speaks in the first few seconds.
    closing_speech_event = asyncio.Event()
    # Fired the moment all questions are covered (answered/skipped).
    # The monitor awaits this instead of sleeping so completion is detected
    # within milliseconds rather than on the next 2-second poll cycle.
    all_questions_done_event = asyncio.Event()

    def _covered_questions() -> set:
        """Coverage for completion: answered or explicitly skipped questions only."""
        _bs = orchestrator.get_questions_to_skip()
        return set(questions_with_user_response) | set(questions_answered_by_user) | set(_bs)

    def _next_uncovered_question(after_question: int) -> int | None:
        _total = len(questions) + len(orchestrator.get_dynamic_questions())
        _covered = _covered_questions()
        _q = max(1, after_question + 1)
        while _q <= _total:
            if _q not in _covered:
                return _q
            _q += 1
        return None

    async def _cancel_active_agent_response(
        reason: str,
        *,
        interrupt_agent: bool = False,
        settle_sec: float = 0.0,
    ) -> bool:
        """Best-effort cancellation before forcing a fresh response turn."""
        if cleanup_started:
            return False
        _cancelled = False
        if realtime_model is not None and len(getattr(realtime_model, "sessions", [])) > 0:
            try:
                _session = realtime_model.sessions[0]
                if hasattr(_session, "response") and hasattr(_session.response, "cancel"):
                    _cancel_result = _session.response.cancel()
                    if inspect.isawaitable(_cancel_result):
                        await _cancel_result
                    _cancelled = True
                    logger.info(f"[FlowControl] Cancelled active response ({reason})")
            except Exception as _cancel_exc:
                logger.debug(f"[FlowControl] Response cancel skipped for {reason}: {_cancel_exc}")
        if interrupt_agent and multimodal_agent is not None and not flow_state.is_terminal:
            try:
                multimodal_agent.interrupt()
                _cancelled = True
                logger.info(f"[FlowControl] Interrupted agent playout ({reason})")
            except Exception as _interrupt_exc:
                logger.debug(f"[FlowControl] Agent interrupt skipped for {reason}: {_interrupt_exc}")
        if _cancelled and settle_sec > 0:
            await asyncio.sleep(settle_sec)
        return _cancelled

    async def _issue_recovery_to_question(target_q: int, *, reason: str) -> None:
        """Issue a targeted recovery prompt to ask a specific next question."""
        nonlocal last_recovery_nudge_ts, _suppress_follow_up_until_ts
        if cleanup_started or flow_state.is_terminal:
            return
        _now = time.monotonic()
        if (_now - last_recovery_nudge_ts) < 1.2:
            return
        _total = len(questions) + len(orchestrator.get_dynamic_questions())
        if target_q < 1 or target_q > _total:
            return
        _skips = questions_answered_by_user | orchestrator.get_questions_to_skip()
        if target_q in _skips:
            return
        if realtime_model is None or len(getattr(realtime_model, "sessions", [])) == 0:
            return
        if target_q <= len(questions):
            _q_text = questions[target_q - 1].get("question", f"Question {target_q}")
        else:
            _dq_map = {
                dq.get("_dynamic_index"): dq.get("question", "")
                for dq in orchestrator.get_dynamic_questions()
            }
            _q_text = _dq_map.get(target_q) or f"Question {target_q}"
        _session = realtime_model.sessions[0]
        _base = await _push_llm_instructions()
        _extra = (
            "\n\n## CRITICAL FLOW RECOVERY\n"
            f"The interview is not complete. Continue with Q{target_q} now.\n"
            "Do NOT mention skipped questions, covered questions, internal recovery, or question numbers aloud.\n"
            f"Ask this question immediately and do not end the interview:\n"
            f"\"{_q_text[:140]}\""
        )
        try:
            await _cancel_active_agent_response(
                f"recovery_q{target_q}",
                interrupt_agent=False,   # Do NOT cut off the agent
                settle_sec=0.18,
            )
            _result = _session.response.create(
                on_duplicate="cancel_existing",
                instructions=_base + _extra,
            )
            if inspect.isawaitable(_result):
                _result = await _result
            if _result is not False:
                last_recovery_nudge_ts = _now
                # Suppress follow-up registration for 4s so the recovery speech is not
                # mistaken for a blocking follow-up probe on the recovered question.
                _suppress_follow_up_until_ts = _now + 4.0
                logger.info(f"[FlowRecovery] Issued recovery prompt for Q{target_q} ({reason})")
        except Exception as _rec_exc:
            logger.warning(f"[FlowRecovery] Failed recovery prompt for Q{target_q}: {_rec_exc}")

    async def _issue_closing_prompt() -> bool:
        """Force a concise closing turn once all questions are covered."""
        if cleanup_started or closing_speech_event.is_set():
            return False
        if realtime_model is None or len(getattr(realtime_model, "sessions", [])) == 0:
            return False
        _session = realtime_model.sessions[0]
        _base = await _push_llm_instructions()
        _extra = (
            "\n\n## CRITICAL COMPLETION\n"
            "The interview is complete.\n"
            "Deliver a brief closing message now.\n"
            "Thank the participant for their time, say the interview is complete, and end politely.\n"
            "Do NOT ask any more questions. Do NOT mention internal state, question numbers, or skipped questions."
        )
        try:
            await _cancel_active_agent_response(
                "forced_closing",
                interrupt_agent=False,
                settle_sec=0.25,
            )
            _result = _session.response.create(
                on_duplicate="cancel_existing",
                instructions=_base + _extra,
            )
            if inspect.isawaitable(_result):
                _result = await _result
            if _result is False:
                logger.info("[QuestionTracker] Closing prompt deferred (active response still settling)")
                return False
            logger.info("[QuestionTracker] Forced closing prompt issued")
            return True
        except Exception as _closing_exc:
            logger.warning(f"[QuestionTracker] Failed to issue closing prompt: {_closing_exc}")
            return False

    def _signal_all_questions_done_if_complete():
        """Set all_questions_done_event if every question is now covered.

        A question counts as 'covered' if:
          - the participant gave a meaningful answer (questions_with_user_response), OR
          - it was smart-skipped / pre-answered (questions_answered_by_user), OR
          - it was branch-skipped by the orchestrator.
        """
        if all_questions_done_event.is_set():
            return
        _total = len(questions) + len(orchestrator.get_dynamic_questions())
        _covered = _covered_questions()
        if len(_covered) >= _total:
            logger.info("[QuestionTracker] All questions covered — signalling monitor immediately")
            all_questions_done_event.set()

    # Register ALL handlers AFTER matcher_future is assigned
    logger.info("[QuestionTracker] Registering speech event handlers")
    multimodal_agent.on("agent_speech_committed", on_agent_speech_committed)
    multimodal_agent.on("agent_speech_interrupted", on_agent_speech_interrupted)
    multimodal_agent.on("user_speech_committed", on_user_speech_committed)
    logger.info(f"[QuestionTracker] Handlers registered for multimodal_agent: {type(multimodal_agent).__name__}")

    # Start the agent IMMEDIATELY to avoid timeout
    logger.info("[QuestionTracker] Starting multimodal agent")
    agent_start_time = time.time()
    multimodal_agent.start(ctx.room, participant)
    logger.info(f"[QuestionTracker] Agent started in {time.time() - agent_start_time:.2f} seconds")

    # sessions is populated synchronously by multimodal_agent.start() via
    # RealtimeModel.session() — no polling needed.  Just log for diagnostics.
    logger.info(
        f"[Startup] Realtime sessions available: {len(getattr(realtime_model, 'sessions', []))}"
    )

    # Attach retry handler to OpenAI realtime logger to recover from transient response failures
    try:
        session = realtime_model.sessions[0] if len(getattr(realtime_model, 'sessions', [])) > 0 else None
        if session is None:
            raise RuntimeError("No realtime sessions available for retry handler")
        class _OpenAIResponseRetryHandler(logging.Handler):
            def __init__(self, session, loop, is_cleanup, should_retry):
                super().__init__()
                self.session = session
                self.loop = loop
                self.is_cleanup = is_cleanup  # callable → bool
                self.should_retry = should_retry  # callable → bool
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
                # Skip retry scheduling if cleanup is already underway
                if self.is_cleanup():
                    return
                msg = self.format(record)
                if 'response generation failed' in msg.lower():
                    if not self.should_retry():
                        logger.info(
                            f"[Retry] Suppressing response retry in phase={flow_state.phase.value} "
                            f"(current_question={flow_state.current_question})"
                        )
                        return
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
                            # Re-check after sleep — cleanup may have started during the wait
                            if self.is_cleanup():
                                logger.debug("[Retry] Cleanup started during retry wait — aborting retry")
                                return
                            if not self.should_retry():
                                logger.info(
                                    f"[Retry] Aborting queued retry in phase={flow_state.phase.value} "
                                    f"(current_question={flow_state.current_question})"
                                )
                                return
                            _retry_result = self.session.response.create(on_duplicate="cancel_new")
                            if inspect.isawaitable(_retry_result):
                                _retry_result = await _retry_result
                            if _retry_result is False:
                                logger.info("[Retry] Skipped retry create because a response is already active")
                            else:
                                logger.info("[Retry] Issued session.response.create() after failure")
                        except Exception as e:
                            logger.error(f"[Retry] Failed to issue response retry: {e}")
                    try:
                        self.loop.create_task(_retry_once())
                    except Exception as e:
                        logger.error(f"[Retry] Failed to schedule retry task: {e}")

        retry_handler = _OpenAIResponseRetryHandler(
            session=session,
            loop=asyncio.get_running_loop(),
            is_cleanup=lambda: cleanup_started,
            should_retry=lambda: flow_state.allows_response_retry(),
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
            # No initial sleep — start monitoring immediately so that early
            # disconnects or rapid completions are caught from the first tick.
            # The participant_disconnected and room_disconnected handlers also
            # trigger cleanup, but the monitor must be active to cover gaps.

            # Send initial state
            if len(questions) > 0 and not questions_asked:
                # Agent should ask first question automatically
                logger.info("[QuestionTracker] Waiting for agent to ask first question...")

            # Monitor for completion
            timeout = 60 * 30  # 30 minutes max
            loop_ref = asyncio.get_running_loop()
            start_time = loop_ref.time()

            def _total_q() -> int:
                """Include dynamically-added questions in the completion ceiling."""
                return len(questions) + len(orchestrator.get_dynamic_questions())

            # Snapshot branch-skipped set once per loop iteration so both
            # the while-condition and the inner early-exit check use the same
            # consistent value.
            _branch_skip_snapshot: set = orchestrator.get_questions_to_skip()
            # Tracks consecutive monitor cycles where all questions appear covered.
            # Requires 2 consecutive 2s cycles before triggering completion,
            # preventing rapid back-to-back question-asking from causing a false early end.
            _all_asked_cycles = 0

            while len(_covered_questions()) < _total_q():
                # Refresh snapshot at the top of each new iteration
                _branch_skip_snapshot = orchestrator.get_questions_to_skip()

                # Check if cleanup has started
                if cleanup_started:
                    logger.info("[QuestionTracker] Cleanup started, exiting monitor")
                    break

                # Check for shutdown request from signal handler
                if shutdown_requested:
                    logger.info("[QuestionTracker] Shutdown requested, triggering cleanup")
                    await cleanup_agent_and_connections(reason="monitor_shutdown_requested")
                    break

                # Wait for the all_questions_done_event (set instantly when any handler
                # marks the last question covered) or fall back to a 2s poll tick so we
                # still catch branch-skip changes that happen outside the handlers.
                try:
                    await asyncio.wait_for(all_questions_done_event.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass  # Normal — just means no event fired, continue polling

                if loop_ref.time() - start_time > timeout:
                    logger.warning("[QuestionTracker] Interview timeout reached")
                    for q_num in questions_asked:
                        if q_num not in questions_completed:
                            logger.info(f"[QuestionTracker] Question {q_num} completed (timeout)")
                            await tracker.mark_question_completed(q_num)
                            async with _transition_lock:
                                questions_completed.add(q_num)
                    await cleanup_agent_and_connections(reason="monitor_timeout")
                    break

                # Check if all questions have been addressed — a question counts as
                # covered if it has a meaningful answer or was smart/branch-skipped.
                # Require 2 consecutive cycles to avoid premature completion.
                _covered_q = _covered_questions()
                if len(_covered_q) >= _total_q():
                    _all_asked_cycles += 1
                    if _all_asked_cycles < 2:
                        logger.info(f"[QuestionTracker] All questions covered — confirming in 0.5s ({_all_asked_cycles}/2)")
                        await asyncio.sleep(0.5)
                        continue
                else:
                    _all_asked_cycles = 0
                    all_questions_done_event.clear()  # Reset so it can fire again if state changes

                if len(_covered_q) >= _total_q():
                    if not closing_speech_event.is_set():
                        await _issue_closing_prompt()
                    # Wait for the agent to deliver the closing message.
                    # closing_speech_event is set by on_agent_speech_committed when it
                    # detects conclusion/thank-you patterns. We fall back to a 12-second
                    # timeout so the monitor never blocks indefinitely if the event is
                    # missed (e.g. the model never says a closing phrase).
                    logger.info("[QuestionTracker] All questions done — waiting for closing speech (max 12s)")
                    try:
                        await asyncio.wait_for(closing_speech_event.wait(), timeout=12)
                        logger.info("[QuestionTracker] Closing speech detected — proceeding to completion")
                    except asyncio.TimeoutError:
                        logger.info("[QuestionTracker] Closing speech timeout — retrying closing prompt")
                        if not closing_speech_event.is_set() and not cleanup_started:
                            await _issue_closing_prompt()
                            try:
                                await asyncio.wait_for(closing_speech_event.wait(), timeout=8)
                                logger.info("[QuestionTracker] Closing speech detected on retry")
                            except asyncio.TimeoutError:
                                logger.info("[QuestionTracker] Second closing attempt timed out — proceeding anyway")

                    # Mark only covered questions as complete (answered/skipped),
                    # never "asked-only" questions.
                    for q_num in questions_asked:
                        if (
                            q_num not in questions_completed
                            and (
                                q_num in questions_with_user_response
                                or q_num in questions_answered_by_user
                                or q_num in _branch_skip_snapshot
                            )
                        ):
                            logger.info(f"[QuestionTracker] Question {q_num} completed (interview ending)")
                            await tracker.mark_question_completed(q_num)
                            async with _transition_lock:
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

                    if _AUTO_DISCONNECT_ON_COMPLETE_DEFAULT:
                        # Wait for the agent to finish delivering the closing message,
                        # then disconnect the room so the frontend receives the disconnect
                        # event and can redirect to the completion screen.
                        await asyncio.sleep(_AUTO_DISCONNECT_DELAY_SEC_DEFAULT)
                        logger.info(
                            f"[QuestionTracker] Auto-disconnecting room after closing message "
                            f"(delay={_AUTO_DISCONNECT_DELAY_SEC_DEFAULT:.1f}s)"
                        )
                        try:
                            await ctx.room.disconnect()
                        except Exception as _dc_exc:
                            logger.warning(f"[QuestionTracker] Auto-disconnect error: {_dc_exc}")
                    else:
                        logger.info(
                            "[QuestionTracker] Auto-disconnect disabled (AUTO_DISCONNECT_ON_COMPLETE=false) "
                            "— keeping room open after completion"
                        )
                    break

            # Post-loop finalization: if the while condition became false before the inner
            # completion block ran (e.g. _all_asked_cycles==1 → continue → condition false),
            # mark any answered-but-not-completed questions now so the summary is accurate.
            # Note: run even if cleanup_started — participant disconnect should not suppress
            # completion accounting for questions that were actually answered.
            if True:
                _final_branch_skip = orchestrator.get_questions_to_skip()
                for _q_num in sorted(questions_asked):
                    if (
                        _q_num not in questions_completed
                        and (
                            _q_num in questions_with_user_response
                            or _q_num in questions_answered_by_user
                            or _q_num in _final_branch_skip
                        )
                    ):
                        logger.info(f"[QuestionTracker] Question {_q_num} completed (post-loop finalization)")
                        await tracker.mark_question_completed(_q_num)
                        async with _transition_lock:
                            questions_completed.add(_q_num)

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
            await cleanup_agent_and_connections(reason="monitor_exception")
    
    # Start completion monitor and track it
    monitor_task = _create_owned_task(
        monitor_completion(),
        name="monitor_completion",
    )
    
    # Send initial state sync and track it
    sync_task = _create_owned_task(
        tracker.sync_state(),
        name="tracker_sync_state",
    )

    # Initialize the conversation — kick off Q1.
    # Only call response.create(); do NOT await conversation.item.create() because
    # that future only resolves on server confirmation (a network round-trip), and if
    # the WebSocket is still completing its handshake the await hangs forever, blocking
    # response.create() and leaving the interview silent.  The system prompt already
    # instructs the model to ask Q1, so no assistant seed message is needed.
    try:
        if not len(getattr(realtime_model, 'sessions', [])) > 0:
            logger.warning("[Init] No realtime sessions — skipping response.create()")
            session = None
        else:
            session = realtime_model.sessions[0]
        if session is not None:
            logger.info("[Init] Issuing initial response.create() to start interview")
            response_result = session.response.create()
            if inspect.isawaitable(response_result):
                await response_result
            logger.info("[Init] Initial response.create() queued")
    except Exception as e:
        logger.error(f"[Init] Failed to initialize conversation: {e}")
        await cleanup_agent_and_connections(reason="init_failed")
        raise

    # Keep this coroutine alive until the interview monitor finishes.
    # If we return early, entrypoint() releases room ownership/lock while
    # background tasks are still running, which can allow duplicate job
    # initialization for the same room and create doubled logs/events.
    _entrypoint_finalizing = False
    try:
        await monitor_task
    except asyncio.CancelledError:
        logger.info("[Entrypoint] Monitor task cancelled")
    except GeneratorExit:
        # During interpreter/process teardown, Python may close the coroutine with
        # GeneratorExit. Do not try to await cleanup in that state or the runtime
        # will emit "coroutine ignored GeneratorExit".
        _entrypoint_finalizing = True
        logger.info("[Entrypoint] GeneratorExit received during shutdown")
        raise
    finally:
        # Ensure resources are released even when completion happens without
        # participant disconnect (e.g. auto-disconnect disabled).
        if not cleanup_started and not _entrypoint_finalizing and not sys.is_finalizing():
            await cleanup_agent_and_connections(reason="monitor_finished")



if __name__ == "__main__":
    logger.info("[Startup] Convo backend worker booting (mode=dev/cli). Waiting for LiveKit job dispatch...")
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            job_memory_warn_mb=2000,  # Warn at 2GB instead of 300MB (8GB system)
            job_memory_limit_mb=4000,  # Hard limit at 4GB
        )
    )