"""
Core chat interview runtime for one participant session.

This module implements ChatInterviewSession, which is the transport-agnostic
chat equivalent of the voice interview loop in agent.py.

Design goals
------------
- Reuse existing interview intelligence:
  - prompt generation
  - orchestration
  - sentiment
  - branching
  - memory
  - smart skip

- Avoid voice-specific dependencies:
  - no LiveKit audio session
  - no RealtimeModel
  - no MultimodalAgent

- Keep primary question progression deterministic:
  - backend decides which primary question comes next
  - LLM is used for:
    - short greetings / transitions
    - concise follow-ups
  - backend controls:
    - question order
    - completion
    - skipping
    - branching state
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import os
from typing import Dict, List, Optional, Set

from convo_backend.agent_runtime.agent.prompts import (
    create_interview_guide,
    get_chat_mode_suffix,
)
from convo_backend.agent_runtime.chat.llm import generate_assistant_reply
from convo_backend.agent_runtime.chat.matcher import (
    detect_preanswered_questions,
    initialize_chat_matcher,
    register_dynamic_question,
)
from convo_backend.agent_runtime.chat.models import (
    ChatMessage,
    ChatSessionState,
    ChatTurnResponse,
)
from convo_backend.analyze.engines import (
    BranchingEngine,
    InterviewContext,
    InterviewMemoryEngine,
    InterviewOrchestrator,
    SentimentEngine,
)
from convo_backend.storage.supabase.supabase_async import (
    fetch_study_and_questions_with_translations_async,
    save_chat_transcript_async,
    set_participant_language_async,
)

logger = logging.getLogger("convo-chat-session")

# UX-only hint for frontend typing indicator
_DEFAULT_TYPING_HINT_MS = 900
_DEMO_MODE_NEXT_QUESTION_PREFIX = "Thank you. Moving to the next question."

# Deterministic MVP rule:
# allow a single follow-up if the answer is shallow
_SHALLOW_COMPLETENESS_THRESHOLD = 0.40
_MAX_FOLLOWUPS_PER_QUESTION = 1


class ChatInterviewSession:
    """
    Runtime object for one text-based interview session.

    Constructor inputs
    ------------------
    session_id : str
        Unique runtime session identifier.

    participant_id : str
        Participant response row ID.

    participant_language : Optional[str]
        Optional language selected by participant at chat start. If provided,
        it is persisted before loading study/questions/agent metadata.

    Internal state
    --------------
    This object owns:
    - loaded study
    - loaded questions
    - loaded agent config
    - resolved participant language
    - base prompt
    - orchestrator
    - interview context
    - semantic matcher
    - chat message history
    - progress state
    - follow-up counters
    - dynamic instruction blocks
    - async lock
    """

    def __init__(
        self,
        session_id: str,
        participant_id: str,
        participant_language: Optional[str] = None,
    ):
        self.session_id = session_id
        self.participant_id = participant_id
        self.requested_participant_language = participant_language
        self._use_mock_data = (
            os.getenv("CHAT_INTERVIEW_USE_MOCK_DATA", "false").strip().lower() == "true"
        )
        self._disable_followups = (
            os.getenv("CHAT_DISABLE_FOLLOWUPS", "false").strip().lower() == "true"
        )

        # Loaded interview configuration
        self.study: Optional[dict] = None
        self.questions: List[dict] = []
        self.agent: Optional[dict] = None
        self.participant_language: Optional[str] = participant_language

        # Prompt / dynamic instruction state
        self.base_prompt: str = ""
        self._memory_ctx_string: str = ""
        self._branch_ctx_string: str = ""
        self._skip_ctx_string: str = ""

        # Orchestration / matching
        self.orchestrator: Optional[InterviewOrchestrator] = None
        self.interview_context: Optional[InterviewContext] = None
        self.matcher = None

        # Transport-level chat state
        self.messages: List[ChatMessage] = []
        self.status: str = "created"

        # Deterministic interview progression state
        self.current_question: Optional[int] = None
        self.questions_asked: Set[int] = set()
        self.questions_completed: Set[int] = set()
        self.questions_answered_by_user: Set[int] = set()
        self.followup_counts: Dict[int, int] = {}

        # Track dynamic question registration so we do not duplicate matcher updates
        self._registered_dynamic_question_indices: Set[int] = set()

        # Concurrency control
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """
        Initialize the chat interview session.

        Responsibilities
        ----------------
        1. persist participant language if provided explicitly by frontend
        2. load study/questions/agent/language via Supabase helper
        3. build base prompt + chat mode suffix
        4. create orchestrator
        5. register engines in required order:
           - SentimentEngine
           - BranchingEngine
           - InterviewMemoryEngine
        6. create InterviewContext
        7. initialize orchestrator
        8. wire memory + branch callbacks
        9. initialize semantic matcher
        10. mark session active

        Raises
        ------
        RuntimeError
            If study or agent config could not be loaded.
        """
        async with self._lock:
            self.status = "initializing"

        if self._use_mock_data:
            logger.warning(
                "[ChatSession] MOCK MODE ENABLED — using local study bundle instead of Supabase"
            )
            if os.getenv("ENVIRONMENT", "").strip().lower() == "production":
                raise RuntimeError("Mock interview mode cannot run in production")

            study, questions, agent, resolved_language = self._load_mock_study_bundle()
        else:
            # If frontend passed a selected language, persist it before loading
            # the session so all translation-aware fetch paths use that language.
            if self.requested_participant_language:
                await set_participant_language_async(
                    participant_id=self.participant_id,
                    language=self.requested_participant_language,
                )

            study, questions, agent, resolved_language = (
                await fetch_study_and_questions_with_translations_async(self.participant_id)
            )

        if study is None or agent is None:
            self.status = "failed"
            raise RuntimeError(
                f"Failed to initialize chat interview session for participant {self.participant_id}"
            )

        self.study = study
        self.questions = questions or []
        self.agent = agent
        self.participant_language = resolved_language or "en"

        # Build the base prompt once. Dynamic memory / branch / skip context
        # will be appended later before each LLM call.
        self.base_prompt = (
            create_interview_guide(
                study=self.study,
                questions=self.questions,
                agent=self.agent,
                participant_language=self.participant_language,
            )
            + "\n\n"
            + get_chat_mode_suffix(self.participant_language)
        )

        # Create orchestrator and register engines in the required order.
        self.orchestrator = InterviewOrchestrator()
        self.orchestrator.register_engine(SentimentEngine())
        self.orchestrator.register_engine(BranchingEngine())
        memory_engine = InterviewMemoryEngine()
        self.orchestrator.register_engine(memory_engine)

        # Wire callbacks so branch/memory updates influence the next text reply.
        memory_engine.set_context_update_callback(self._on_memory_update)

        branching_engine = self.orchestrator.get_engine("branching")
        if branching_engine and hasattr(branching_engine, "set_prompt_update_callback"):
            branching_engine.set_prompt_update_callback(self._on_branch_update)

        # Create shared interview context for all engines.
        study_language = (
            (self.study.get("language") if isinstance(self.study, dict) else None)
            or "en"
        )

        self.interview_context = InterviewContext(
            study_id=str(self.study.get("id", "")),
            study_language=study_language,
            participant_language=self.participant_language,
            participant_id=self.participant_id,
            questions=self.questions,
            total_questions=len(self.questions),
        )

        await self.orchestrator.initialize(self.interview_context)

        # Prepare matcher question list. Prefer translated question text when available
        # so Smart Skip behavior aligns with the language shown to the participant.
        questions_for_matching = self._build_questions_for_matching(
            questions=self.questions,
            participant_language=self.participant_language,
            study_language=study_language,
        )

        self.matcher = await initialize_chat_matcher(
            questions=questions_for_matching,
            participant_language=self.participant_language,
            study_language=self.participant_language
            if self.participant_language != study_language
            else study_language,
            precomputed_embeddings=None,
        )

        async with self._lock:
            self.status = "active"

        logger.info(
            f"[ChatSession] Initialized session_id={self.session_id}, "
            f"participant_id={self.participant_id}, "
            f"participant_language={self.participant_language}, "
            f"questions={len(self.questions)}"
        )

    def _build_current_instructions(self) -> str:
        """
        Build the current instruction block for the next LLM call.

        This replaces the realtime session update pattern used by voice mode.
        Chat mode simply rebuilds the complete active instructions before each
        text generation call.

        Includes
        --------
        - base prompt
        - memory context
        - branching context
        - smart-skip context
        - fixed text-chat constraints
        """
        fixed_chat_block = f"""
---
## Active Chat Runtime Rules
- This interview is happening via text chat only.
- Keep responses concise, clear, and conversational.
- Ask one question at a time.
- Do not refer to microphones, audio quality, speaking, hearing, or listening.
- Keep writing in {self.participant_language or "en"} throughout.
- Avoid long monologues unless summarizing briefly before the next question.
""".strip()

        parts = [
            self.base_prompt.strip(),
            self._memory_ctx_string.strip(),
            self._branch_ctx_string.strip(),
            self._skip_ctx_string.strip(),
            fixed_chat_block,
        ]

        return "\n\n".join(part for part in parts if part)

    async def _on_memory_update(self, context_string: str) -> None:
        """
        Store the latest memory context block for future LLM calls.

        The memory engine uses this callback after finalizing per-question summaries.
        """
        self._memory_ctx_string = (context_string or "").strip()

    async def _on_branch_update(self, instruction_update: str) -> None:
        """
        Append branching instructions and register new dynamic questions in matcher.

        Why this matters
        ----------------
        - The next assistant reply must reflect branch decisions immediately.
        - Smart Skip should continue working even for dynamic follow-up questions.
        """
        if instruction_update and instruction_update.strip():
            if self._branch_ctx_string:
                self._branch_ctx_string += "\n\n"
            self._branch_ctx_string += instruction_update.strip()

        # If branching inserted new dynamic questions, register them once.
        if not self.interview_context or not self.matcher:
            return

        for dq in self.interview_context.dynamic_questions:
            dynamic_index = dq.get("_dynamic_index")
            question_text = (dq.get("question") or "").strip()

            if not dynamic_index or not question_text:
                continue

            if dynamic_index in self._registered_dynamic_question_indices:
                continue

            await register_dynamic_question(
                matcher=self.matcher,
                question_text=question_text,
                question_index=dynamic_index,
            )
            self._registered_dynamic_question_indices.add(dynamic_index)

    async def start(self) -> ChatTurnResponse:
        """
        Start the interview.

        Deterministic startup behavior
        ------------------------------
        The backend decides the first primary question. The LLM may help produce
        a short opening line, but it does NOT choose the first question.

        Returns
        -------
        ChatTurnResponse
            First assistant message + frontend-safe state payload.
        """
        if self.status == "created":
            await self.initialize()

        if not self.interview_context:
            raise RuntimeError("Chat interview session was not initialized")

        first_question_index = self.interview_context.get_next_question_index()

        # No questions at all: end immediately with the study closing message.
        if first_question_index is None:
            closing_text = self._get_closing_message()
            assistant_message = ChatMessage(
                role="assistant",
                content=closing_text,
                meta={"type": "closing"},
            )
            self.messages.append(assistant_message)
            self.status = "completed"
            await self._persist_transcript_snapshot()

            return ChatTurnResponse(
                assistant_message=assistant_message,
                state=self._serialize_state(),
                interview_completed=True,
                typing_hint_ms=_DEFAULT_TYPING_HINT_MS,
            )

        question_text = self._get_question_text(first_question_index)

        # Deterministic state update: backend marks the first question as asked.
        self.questions_asked.add(first_question_index)
        self.current_question = first_question_index

        async with self.interview_context._lock:
            self.interview_context.questions_asked.add(first_question_index)
            self.interview_context.current_question_index = first_question_index

        # Generate a short greeting + exact first question text.
        assistant_text = await self._generate_opening_message(question_text)
        assistant_message = ChatMessage(
            role="assistant",
            content=assistant_text,
            meta={"type": "main_question", "question_index": first_question_index},
        )
        self.messages.append(assistant_message)
        await self._persist_transcript_snapshot()

        logger.info(
            f"[ChatSession] Started session_id={self.session_id} with Q{first_question_index}"
        )

        return ChatTurnResponse(
            assistant_message=assistant_message,
            state=self._serialize_state(),
            interview_completed=False,
            typing_hint_ms=_DEFAULT_TYPING_HINT_MS,
        )

    async def submit_user_message(self, text: str) -> ChatTurnResponse:
        """
        Main turn handler for participant chat responses.

        Exact flow
        ----------
        1. store user message
        2. sync active question into InterviewContext
        3. run engines
        4. run Smart Skip detection
        5. decide follow-up vs transition
        6. finalize current question if transitioning
        7. compute next question
        8. completion check
        9. generate assistant reply
        10. mark next question started when applicable
        11. return ChatTurnResponse
        """
        cleaned_text = (text or "").strip()
        if not cleaned_text:
            raise ValueError("Participant message cannot be empty")

        if not self.interview_context or not self.orchestrator:
            raise RuntimeError("Chat interview session is not initialized")

        if self.status in {"completed", "closed"}:
            raise RuntimeError(f"Cannot submit message to session with status '{self.status}'")

        # Step 1 — store user message
        user_message = ChatMessage(role="participant", content=cleaned_text)
        self.messages.append(user_message)

        # Step 2 — sync active question into InterviewContext
        async with self.interview_context._lock:
            self.interview_context.current_question_index = self.current_question

        # Step 3 — run engines
        await self.orchestrator.on_user_speech(cleaned_text)

        # Step 4 — Smart Skip detection
        exclude_indices = (
            self.questions_asked
            | self.questions_answered_by_user
            | self.orchestrator.get_questions_to_skip()
        )
        logger.info(
            f"[ChatSession] Smart Skip evaluating current_q={self.current_question}, "
            f"asked={sorted(self.questions_asked)}, "
            f"user_skipped={sorted(self.questions_answered_by_user)}, "
            f"branch_skipped={sorted(self.orchestrator.get_questions_to_skip())}, "
            f"exclude_indices={sorted(exclude_indices)}"
        )

        newly_answered = await detect_preanswered_questions(
            matcher=self.matcher,
            user_text=cleaned_text,
            exclude_indices=exclude_indices,
            threshold=0.55,
        )

        # Never smart-skip the currently active question that the participant is
        # actively answering right now.
        if self.current_question is not None:
            newly_answered.discard(self.current_question)

        if newly_answered:
            self.questions_answered_by_user.update(newly_answered)

            async with self.interview_context._lock:
                self.interview_context.questions_skipped_by_user.update(newly_answered)

            new_skip_block = self._build_skip_instruction_block(newly_answered)
            if self._skip_ctx_string:
                self._skip_ctx_string += "\n\n"
            self._skip_ctx_string += new_skip_block

            logger.info(
                f"[ChatSession] Smart Skip marked questions as already answered: {sorted(newly_answered)}"
            )
        else:
            logger.info("[ChatSession] Smart Skip did not mark any additional questions")

        # Step 5 — decide follow-up vs transition using deterministic MVP rule
        ask_followup = False
        current_q = self.current_question

        if current_q is not None:
            memory_engine = self.orchestrator.get_engine("memory")
            completeness_score = 0.0

            if memory_engine and hasattr(memory_engine, "get_completeness_score"):
                completeness_score = memory_engine.get_completeness_score(
                    current_q,
                    self.interview_context,
                )

            used_followups = self.followup_counts.get(current_q, 0)

            if (
                not self._disable_followups
                and completeness_score < _SHALLOW_COMPLETENESS_THRESHOLD
                and used_followups < _MAX_FOLLOWUPS_PER_QUESTION
            ):
                ask_followup = True
                self.followup_counts[current_q] = used_followups + 1

        # Step 6 — finalize current question on transition
        if not ask_followup and current_q is not None:
            await self._finalize_current_question(current_q)

        # Step 7 — compute next question
        next_question_index: Optional[int] = None
        if not ask_followup:
            next_question_index = self.interview_context.get_next_question_index()
            logger.info(
                f"[ChatSession] Deterministic progression selected next_question_index="
                f"{next_question_index} with skipped={sorted(self.questions_answered_by_user)}"
            )

        # Step 8 — completion check
        if not ask_followup and next_question_index is None:
            closing_text = self._get_closing_message()
            assistant_message = ChatMessage(
                role="assistant",
                content=closing_text,
                meta={"type": "closing"},
            )
            self.messages.append(assistant_message)
            self.status = "completed"
            self.current_question = None
            await self._persist_transcript_snapshot()

            logger.info(f"[ChatSession] Completed session_id={self.session_id}")

            return ChatTurnResponse(
                assistant_message=assistant_message,
                state=self._serialize_state(),
                interview_completed=True,
                typing_hint_ms=_DEFAULT_TYPING_HINT_MS,
            )

        # Step 9 — generate assistant reply
        if ask_followup and current_q is not None:
            current_question_text = self._get_question_text(current_q)
            assistant_text = await self._generate_followup_message(
                current_question_index=current_q,
                current_question_text=current_question_text,
            )
            assistant_message = ChatMessage(
                role="assistant",
                content=assistant_text,
                meta={"type": "follow_up", "question_index": current_q},
            )

        else:
            # Deterministic progression: backend picks exact next primary question.
            assert next_question_index is not None  # for type clarity
            next_question_text = self._get_question_text(next_question_index)

            assistant_text = await self._generate_next_question_message(
                next_question_index=next_question_index,
                next_question_text=next_question_text,
            )
            assistant_message = ChatMessage(
                role="assistant",
                content=assistant_text,
                meta={"type": "main_question", "question_index": next_question_index},
            )

            # Step 10 — mark question started
            self.questions_asked.add(next_question_index)
            self.current_question = next_question_index

            async with self.interview_context._lock:
                self.interview_context.questions_asked.add(next_question_index)
                self.interview_context.current_question_index = next_question_index

        # Step 11 — store assistant reply and return response
        self.messages.append(assistant_message)
        await self._persist_transcript_snapshot()

        return ChatTurnResponse(
            assistant_message=assistant_message,
            state=self._serialize_state(),
            interview_completed=False,
            typing_hint_ms=_DEFAULT_TYPING_HINT_MS,
        )

    def _build_skip_instruction_block(self, skipped_questions: Set[int]) -> str:
        """
        Build a Smart Skip instruction block for future LLM calls.

        This mirrors the intent of the Smart Skip notes in agent.py:
        tell the model not to re-ask future questions that the participant
        already covered earlier.
        """
        if not skipped_questions:
            return ""

        lines = [
            "---",
            "## Smart Skip — Already Covered by Participant",
            "The participant already addressed the following future question(s).",
            "Do NOT ask them again:",
        ]

        for q_idx in sorted(skipped_questions):
            q_text = self._get_question_text(q_idx)
            lines.append(f'  - Q{q_idx}: "{q_text[:120]}"')

        lines.append("---")
        return "\n".join(lines)

    def _serialize_state(self) -> ChatSessionState:
        """
        Build a frontend-safe state payload.

        Returns
        -------
        ChatSessionState
            Stable transport-level session state for the API/frontend.
        """
        skipped_questions = set(self.questions_answered_by_user)

        if self.interview_context:
            skipped_questions |= self.interview_context.questions_skipped_by_branch

        dynamic_question_count = (
            len(self.interview_context.dynamic_questions)
            if self.interview_context
            else 0
        )

        return ChatSessionState(
            session_id=self.session_id,
            participant_id=self.participant_id,
            status=self.status,
            current_question_index=self.current_question,
            total_questions=len(self.questions),
            questions_asked=sorted(self.questions_asked),
            questions_completed=sorted(self.questions_completed),
            questions_skipped=sorted(skipped_questions),
            dynamic_question_count=dynamic_question_count,
        )

    async def close(self) -> None:
        """
        Clean up chat session resources.

        Responsibilities
        ----------------
        - shut down orchestrator
        - close matcher if supported
        - clear matcher reference
        - mark session closed
        """
        if self.orchestrator:
            try:
                await self.orchestrator.shutdown()
            except Exception as exc:
                logger.warning(f"[ChatSession] Orchestrator shutdown warning: {exc}")

        if self.matcher is not None and hasattr(self.matcher, "close"):
            try:
                result = self.matcher.close()
                if inspect.isawaitable(result):
                    await result
            except Exception as exc:
                logger.warning(f"[ChatSession] Matcher close warning: {exc}")

        self.matcher = None

        # Persist transcript BEFORE updating status so that if persistence
        # fails the status hasn't already flipped — the session stays in its
        # prior state and the failure is visible rather than silently lost.
        await self._persist_transcript_snapshot()

        # Preserve completed interviews; only incomplete sessions should be
        # downgraded to a closed/cancelled terminal state on cleanup.
        if self.status != "completed":
            self.status = "closed"

        logger.info(f"[ChatSession] Closed session_id={self.session_id}")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _build_transcript_payload(self) -> dict:
        """
        Build a normalized transcript-like payload for chat mode.

        This payload is stored in studies_participant_responses.transcript so
        downstream consumers can read a stable interview artifact without needing
        a separate chat-specific schema.

        Shape
        -----
        {
            "interview_mode": "chat",
            "participant_id": "...",
            "study_id": "...",
            "participant_language": "en",
            "status": "active",
            "messages": [
                {
                    "speaker": "assistant",
                    "text": "...",
                    "timestamp": 1710000000.0,
                    "meta": {...}
                },
                ...
            ]
        }
        """
        study_id = ""
        if self.study:
            study_id = str(self.study.get("id", ""))

        normalized_messages = []
        for msg in self.messages:
            normalized_messages.append({
                "speaker": msg.role,
                "text": msg.content,
                "timestamp": msg.timestamp,
                "meta": msg.meta,
            })

        return {
            "interview_mode": "chat",
            "participant_id": self.participant_id,
            "study_id": study_id,
            "participant_language": self.participant_language or "en",
            "status": self.status,
            "messages": normalized_messages,
        }

    async def _persist_transcript_snapshot(self) -> None:
        """
        Persist the current chat transcript snapshot to storage.

        This is a best-effort persistence step used after:
        - interview start
        - each completed chat turn
        - interview completion
        - session close

        Errors are logged but not raised so the live interview experience is not
        interrupted by transient storage failures.

        In mock mode, persistence is skipped entirely.
        """
        if self._use_mock_data:
            logger.info("[ChatSession] Mock mode enabled — transcript persistence skipped")
            return

        try:
            payload = self._build_transcript_payload()

            await save_chat_transcript_async(
                participant_id=self.participant_id,
                transcript_payload=payload,
                participant_language=self.participant_language or "en",
                status=self.status,
                is_complete=self.status == "completed",
            )
        except Exception as exc:
            logger.warning(f"[ChatSession] Failed to persist transcript snapshot: {exc}")

    def _load_mock_study_bundle(self) -> tuple[dict, list[dict], dict, str]:
        """
        Return a mock study/questions/agent bundle for local smoke testing.

        This allows the chat runtime to be tested without Supabase access.

        Enabled when:
            CHAT_INTERVIEW_USE_MOCK_DATA=true

        Returns
        -------
        tuple
            (study, questions, agent, participant_language)
        """
        participant_language = self.requested_participant_language or "en"

        study = {
            "id": "mock-study-001",
            "title": "Mock Chat Interview Study",
            "goal": "Smoke test the text-based interview runtime end-to-end.",
            "context": "This is mock data used for local backend validation.",
            "language": "en",
            "endMessage": "Thank you for your time, this concludes the interview",
        }

        questions = [
            {
                "id": "mock-q1",
                "question": "Tell me about the last time you used a travel booking product.",
                "presentation_mode": "IN_DEPTH_ANSWER",
                "question_type": "OPEN_ENDED",
                "question_type_configuration": {},
                "order": 1,
                "translated_question": None,
                "has_cached_translation": False,
                "needs_runtime_translation": False,
                "target_language": participant_language,
                "branching_rules": [],
            },
            {
                "id": "mock-q2",
                "question": "What was the most frustrating part of that experience?",
                "presentation_mode": "IN_DEPTH_ANSWER",
                "question_type": "OPEN_ENDED",
                "question_type_configuration": {},
                "order": 2,
                "translated_question": None,
                "has_cached_translation": False,
                "needs_runtime_translation": False,
                "target_language": participant_language,
                "branching_rules": [],
            },
            {
                "id": "mock-q3",
                "question": "What would you improve first in that booking flow?",
                "presentation_mode": "SHORT_ANSWER",
                "question_type": "OPEN_ENDED",
                "question_type_configuration": {},
                "order": 3,
                "translated_question": None,
                "has_cached_translation": False,
                "needs_runtime_translation": False,
                "target_language": participant_language,
                "branching_rules": [],
            },
        ]

        agent = {
            "tone": "professional and conversational",
            "confidence": "high",
            "instructions": "Be concise, curious, and neutral.",
        }

        return study, questions, agent, participant_language

    def _build_questions_for_matching(
        self,
        questions: List[dict],
        participant_language: str,
        study_language: str,
    ) -> List[dict]:
        """
        Build matcher question payloads aligned with the participant-visible language.

        Strategy
        --------
        - If participant language differs from study language and a cached
          translated_question exists, use that translated text.
        - Otherwise use the original question text.

        This makes Smart Skip behavior closer to the language shown in the UI.
        """
        result: List[dict] = []

        for q in questions:
            q_copy = dict(q)
            translated = q.get("translated_question")

            if (
                participant_language != study_language
                and translated
                and str(translated).strip()
            ):
                q_copy["question"] = translated

            result.append(q_copy)

        return result

    def _get_question_text(self, question_index: int) -> str:
        """
        Resolve question text for both base and dynamic questions.

        Returns
        -------
        str
            Question text for the requested index, or a safe fallback.
        """
        if 1 <= question_index <= len(self.questions):
            question = self.questions[question_index - 1]
            translated = question.get("translated_question")
            if translated and str(translated).strip():
                return str(translated).strip()
            return str(question.get("question", f"Question {question_index}")).strip()

        if self.interview_context:
            for dq in self.interview_context.dynamic_questions:
                if dq.get("_dynamic_index") == question_index:
                    return str(dq.get("question", f"Question {question_index}")).strip()

        return f"Question {question_index}"

    async def _finalize_current_question(self, question_index: int) -> None:
        """
        Finalize memory summary and mark the current question completed.

        This is called only when transitioning away from a question.
        """
        if question_index in self.questions_completed:
            return

        memory_engine = self.orchestrator.get_engine("memory") if self.orchestrator else None
        question_text = self._get_question_text(question_index)

        if memory_engine and hasattr(memory_engine, "finalize_question_summary"):
            try:
                await memory_engine.finalize_question_summary(
                    question_index=question_index,
                    question_text=question_text,
                    context=self.interview_context,
                )
            except Exception as exc:
                logger.warning(
                    f"[ChatSession] Memory finalize warning for Q{question_index}: {exc}"
                )

        self.questions_completed.add(question_index)

        async with self.interview_context._lock:
            self.interview_context.questions_completed.add(question_index)

    def _get_closing_message(self) -> str:
        """
        Return the exact configured closing message when available.
        """
        if self.study:
            return self.study.get(
                "endMessage",
                "Thank you for your time, this concludes the interview",
            )
        return "Thank you for your time, this concludes the interview"

    async def _generate_opening_message(self, first_question_text: str) -> str:
        """
        Generate a short greeting plus the exact first question text.

        The backend chooses the primary question deterministically.
        The LLM is only used to make the opening line more natural in the
        selected participant language.

        Fallback on error: return the exact first question text only.
        """
        instructions = (
            self._build_current_instructions()
            + "\n\n"
            + "For your next response: write a very short greeting in the participant's language, "
              "then ask the exact primary question shown below verbatim. "
              "Do not add any extra question beyond it.\n"
            + f'Exact question to ask: "{first_question_text}"'
        )

        try:
            reply = await generate_assistant_reply(
                instructions=instructions,
                messages=self.messages,
                max_tokens=180,
            )
            return reply
        except Exception as exc:
            logger.warning(f"[ChatSession] Opening message generation failed, using fallback: {exc}")
            return first_question_text

    async def _generate_followup_message(
        self,
        current_question_index: int,
        current_question_text: str,
    ) -> str:
        """
        Generate one concise follow-up for the current topic only.

        Rules
        -----
        - stay on the current topic
        - ask one concise follow-up only
        - do not move to the next primary question
        """
        instructions = (
            self._build_current_instructions()
            + "\n\n"
            + "For your next response: stay on the current topic only.\n"
            + "Ask exactly one concise follow-up question.\n"
            + "Do not move to the next primary question yet.\n"
            + "Do not ask two questions.\n"
            + f"Current active question index: {current_question_index}\n"
            + f'Current active question text: "{current_question_text}"'
        )

        try:
            return await generate_assistant_reply(
                instructions=instructions,
                messages=self.messages,
                max_tokens=140,
            )
        except Exception as exc:
            logger.warning(f"[ChatSession] Follow-up generation failed, using fallback: {exc}")
            return "Could you tell me a bit more about that?"

    async def _generate_next_question_message(
        self,
        next_question_index: int,
        next_question_text: str,
    ) -> str:
        """
        Generate a short transition plus the exact next primary question text.

        The backend decides the next primary question deterministically.
        The LLM may add a short acknowledgment/transition, but it must ask
        the exact supplied question text.
        """
        if self._disable_followups:
            return f"{_DEMO_MODE_NEXT_QUESTION_PREFIX} {next_question_text}"

        instructions = (
            self._build_current_instructions()
            + "\n\n"
            + "For your next response: write one short acknowledgment or transition in the participant's language, "
              "then ask the exact primary question shown below verbatim.\n"
            + "Do not ask any other question.\n"
            + f"Next primary question index: {next_question_index}\n"
            + f'Exact question to ask: "{next_question_text}"'
        )

        try:
            return await generate_assistant_reply(
                instructions=instructions,
                messages=self.messages,
                max_tokens=180,
            )
        except Exception as exc:
            logger.warning(
                f"[ChatSession] Next-question generation failed, using fallback: {exc}"
            )
            return next_question_text
