"""
Optimized question tracking implementation with improved performance and memory efficiency.
Consolidates best features from all semantic matchers while removing redundancy.
"""

import time
import json
import logging
import asyncio
from datetime import datetime
from typing import Dict, Optional, Set, List, Tuple
from dataclasses import dataclass, field
from enum import Enum
import re

from livekit.agents import JobContext
from sentence_transformers import SentenceTransformer, util
import torch

logger = logging.getLogger("question-tracker")


class QuestionState(Enum):
    """Enum for question states to avoid string comparisons."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


@dataclass
class TrackerConfig:
    """Configuration for question tracker to avoid magic numbers."""
    similarity_threshold: float = 0.65
    cache_size_limit: int = 50
    heartbeat_interval: int = 30
    completion_timeout: int = 1800  # 30 minutes
    follow_up_word_limit: int = 12
    answer_word_minimum: int = 3
    embedding_model: str = 'all-MiniLM-L6-v2'


class OptimizedQuestionTracker:
    """
    Optimized question tracker with reduced memory footprint and improved performance.
    
    Key optimizations:
    - Single event buffer to batch updates
    - Enum-based states for faster comparisons
    - Lazy initialization of resources
    - Reduced async task creation
    """
    
    __slots__ = ('ctx', 'participant_id', 'total_questions', 'current_question',
                 'question_states', 'start_time', '_event_buffer', '_last_flush',
                 'config')
    
    def __init__(self, ctx: JobContext, participant_id: str, total_questions: int,
                 config: Optional[TrackerConfig] = None):
        """Initialize tracker with minimal resource allocation."""
        self.ctx = ctx
        self.participant_id = participant_id
        self.total_questions = total_questions
        self.current_question = 0
        self.question_states: Dict[int, QuestionState] = {}
        self.start_time = time.time()
        self._event_buffer: List[Dict] = []
        self._last_flush = time.time()
        self.config = config or TrackerConfig()
        
    async def update_question_state(self, question_num: int, state: QuestionState) -> None:
        """
        Update question state with batched event sending.
        
        Optimization: Batches multiple state changes before sending to reduce network overhead.
        """
        old_state = self.question_states.get(question_num)
        
        # Skip if no state change
        if old_state == state:
            return
            
        self.question_states[question_num] = state
        
        # Update current question for in_progress state
        if state == QuestionState.IN_PROGRESS:
            self.current_question = question_num
        
        # Create event
        event = {
            "type": f"question_{state.value}",
            "questionNumber": question_num,
            "participantId": self.participant_id,
            "timestamp": datetime.utcnow().isoformat(),  # Use UTC for consistency
            "totalQuestions": self.total_questions
        }
        
        # Add to buffer
        self._event_buffer.append(event)
        
        # Flush if buffer is full or time threshold reached
        if len(self._event_buffer) >= 5 or (time.time() - self._last_flush) > 1.0:
            await self._flush_events()
    
    async def _flush_events(self) -> None:
        """
        Flush event buffer to data channel.
        
        Optimization: Sends multiple events in a single payload.
        """
        if not self._event_buffer:
            return
            
        try:
            # Batch all events into single payload
            batch_event = {
                "type": "batch_update",
                "events": self._event_buffer,
                "source": "backend_agent",
                "sessionTime": time.time() - self.start_time
            }
            
            payload = json.dumps(batch_event).encode('utf-8')
            
            # Single publish for all events
            await self.ctx.room.local_participant.publish_data(
                payload=payload,
                reliable=True,
                topic="question_tracking"
            )
            
            # Log summary instead of individual events
            event_types = [e["type"] for e in self._event_buffer]
            logger.info(f"[Tracker] Flushed {len(self._event_buffer)} events: {event_types}")
            
            # Clear buffer
            self._event_buffer.clear()
            self._last_flush = time.time()
            
        except Exception as e:
            logger.error(f"[Tracker] Failed to flush events: {e}", exc_info=True)
    
    async def sync_state(self) -> None:
        """Send current state for synchronization."""
        # Convert states to strings for JSON serialization
        state_dict = {k: v.value for k, v in self.question_states.items()}
        
        event = {
            "type": "state_sync",
            "participantId": self.participant_id,
            "timestamp": datetime.utcnow().isoformat(),
            "currentQuestion": self.current_question,
            "questionStates": state_dict,
            "totalQuestions": self.total_questions,
            "source": "backend_agent",
            "sessionTime": time.time() - self.start_time
        }
        
        try:
            payload = json.dumps(event).encode('utf-8')
            await self.ctx.room.local_participant.publish_data(
                payload=payload,
                reliable=True,
                topic="question_tracking"
            )
            logger.info("[Tracker] State synchronized")
        except Exception as e:
            logger.error(f"[Tracker] Failed to sync state: {e}")


class OptimizedSemanticMatcher:
    """
    Unified semantic matcher combining best features from all implementations.
    
    Key optimizations:
    - Singleton pattern for model loading
    - LRU cache for embeddings
    - Compiled regex patterns
    - Vectorized operations where possible
    """
    
    _instance = None
    _model = None
    _compiled_patterns = {}
    
    def __new__(cls, *args, **kwargs):
        """Singleton pattern to avoid multiple model loads."""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self, questions: List[Dict], config: Optional[TrackerConfig] = None):
        """Initialize matcher with optimized resource allocation."""
        # Skip initialization if already done (singleton)
        if hasattr(self, '_initialized'):
            return
            
        self.config = config or TrackerConfig()
        self.questions = questions
        self.question_texts = [q.get('question', '') for q in questions]
        
        # Lazy load model (shared across all instances)
        if OptimizedSemanticMatcher._model is None:
            logger.info("Loading embedding model (singleton)...")
            OptimizedSemanticMatcher._model = SentenceTransformer(
                self.config.embedding_model,
                device='cpu'  # Force CPU to avoid GPU memory issues
            )
        
        self.model = OptimizedSemanticMatcher._model
        
        # Pre-compute question embeddings once
        logger.info("Computing question embeddings...")
        self.question_embeddings = self.model.encode(
            self.question_texts,
            convert_to_tensor=True,
            show_progress_bar=False,
            batch_size=32  # Process in batches for memory efficiency
        )
        
        # Initialize LRU cache for embeddings
        self._embedding_cache = {}
        self._cache_order = []
        
        # Compile regex patterns once
        self._compile_patterns()
        
        self._initialized = True
    
    def _compile_patterns(self) -> None:
        """Pre-compile all regex patterns for better performance."""
        if OptimizedSemanticMatcher._compiled_patterns:
            return
            
        patterns = {
            'explicit_q_num': re.compile(r"question (?:number )?(\d+)", re.IGNORECASE),
            'ordinal_q': re.compile(r"(\d+)(?:st|nd|rd|th) question", re.IGNORECASE),
            'follow_up': re.compile(
                r"tell me more|could you (?:elaborate|explain)|what (?:about|specifically)|"
                r"when you (?:say|said)|interesting|thanks for|no worries|take your time",
                re.IGNORECASE
            ),
            'one_word': re.compile(r"\b(?:one|single) word\b", re.IGNORECASE),
            'comparison': re.compile(r"\b(?:compare|comparison|versus|vs)\b", re.IGNORECASE),
            'suggestion': re.compile(r"\b(?:suggest|recommend|add|remove|improve)\b", re.IGNORECASE),
        }
        OptimizedSemanticMatcher._compiled_patterns = patterns
    
    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Optimized question detection using cached embeddings and compiled patterns.
        
        Returns question number (1-indexed) or None.
        """
        if not agent_speech or len(agent_speech.strip()) < 10:
            return None
        
        # Fast path: Check explicit markers first
        patterns = OptimizedSemanticMatcher._compiled_patterns
        
        # Check for "question N" pattern
        match = patterns['explicit_q_num'].search(agent_speech)
        if match:
            q_num = int(match.group(1))
            if 1 <= q_num <= len(self.questions):
                return q_num
        
        # Check for "Nth question" pattern
        match = patterns['ordinal_q'].search(agent_speech)
        if match:
            q_num = int(match.group(1))
            if 1 <= q_num <= len(self.questions):
                return q_num
        
        # Semantic matching with cached embeddings
        agent_embedding = self._get_cached_embedding(agent_speech)
        
        # Vectorized similarity computation
        similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
        
        # Find best match with structural bonuses
        best_idx = -1
        best_score = 0.0
        
        for idx, base_score in enumerate(similarities):
            score = base_score.item()
            
            # Apply lightweight structural bonus (avoid heavy computation)
            if score > 0.4:  # Only check bonuses for promising candidates
                score += self._calculate_fast_bonus(agent_speech, self.question_texts[idx])
            
            if score > best_score:
                best_score = score
                best_idx = idx
        
        if best_score >= self.config.similarity_threshold:
            return best_idx + 1  # Convert to 1-indexed
        
        return None
    
    def _get_cached_embedding(self, text: str) -> torch.Tensor:
        """
        Get embedding with LRU caching.
        
        Optimization: Maintains fixed-size cache to prevent memory growth.
        """
        # Check cache
        if text in self._embedding_cache:
            # Move to end (most recently used)
            self._cache_order.remove(text)
            self._cache_order.append(text)
            return self._embedding_cache[text]
        
        # Compute embedding
        embedding = self.model.encode(
            text,
            convert_to_tensor=True,
            show_progress_bar=False
        )
        
        # Update cache with LRU eviction
        if len(self._embedding_cache) >= self.config.cache_size_limit:
            # Remove least recently used
            lru_key = self._cache_order.pop(0)
            del self._embedding_cache[lru_key]
        
        self._embedding_cache[text] = embedding
        self._cache_order.append(text)
        
        return embedding
    
    def _calculate_fast_bonus(self, agent_speech: str, question: str) -> float:
        """
        Calculate structural bonus using pre-compiled patterns.
        
        Optimization: Uses compiled regex and early exits.
        """
        patterns = OptimizedSemanticMatcher._compiled_patterns
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        
        bonus = 0.0
        
        # Fast pattern checks with early exit
        if "one word" in question_lower and patterns['one_word'].search(agent_lower):
            return 0.15
        
        if "compare" in question_lower and patterns['comparison'].search(agent_lower):
            bonus += 0.10
        
        if ("suggest" in question_lower or "improve" in question_lower) and \
           patterns['suggestion'].search(agent_lower):
            bonus += 0.10
        
        return min(bonus, 0.2)  # Cap total bonus
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Optimized follow-up detection using compiled patterns.
        
        Returns True if speech is a follow-up question.
        """
        if not agent_speech:
            return False
        
        # Fast check for short utterances
        word_count = len(agent_speech.split())
        if word_count <= 5:
            return True  # Very short utterances are usually follow-ups
        
        # Check against compiled pattern
        patterns = OptimizedSemanticMatcher._compiled_patterns
        return bool(patterns['follow_up'].search(agent_speech))


async def create_optimized_agent_handler(
    tracker: OptimizedQuestionTracker,
    matcher: OptimizedSemanticMatcher,
    questions: List[Dict]
) -> Tuple[callable, callable]:
    """
    Create optimized event handlers for agent speech monitoring.
    
    Returns tuple of (on_speech_committed, on_speech_interrupted) handlers.
    """
    # Shared state using closure (avoids class overhead)
    state = {
        'current_question': None,
        'questions_asked': set(),
        'questions_completed': set(),
        'last_speech': "",
        'pending_completion': None  # Track pending completion task
    }
    
    async def on_agent_speech_committed(msg):
        """Optimized handler for agent speech events."""
        agent_text = msg.content if hasattr(msg, 'content') else str(msg)
        
        # Deduplication check
        if agent_text == state['last_speech']:
            return
        state['last_speech'] = agent_text
        
        # Skip very short utterances
        if len(agent_text) < 20:
            return
        
        # Detect question type
        is_follow_up = matcher.is_follow_up_question(agent_text)
        
        if not is_follow_up:
            detected_question = matcher.find_question_in_speech(agent_text)
            
            if detected_question and detected_question not in state['questions_asked']:
                # Cancel any pending completion
                if state['pending_completion']:
                    state['pending_completion'].cancel()
                    state['pending_completion'] = None
                
                # Handle question transition
                if state['current_question'] and \
                   state['current_question'] != detected_question and \
                   state['current_question'] not in state['questions_completed']:
                    # Mark previous as completed
                    await tracker.update_question_state(
                        state['current_question'],
                        QuestionState.COMPLETED
                    )
                    state['questions_completed'].add(state['current_question'])
                
                # Start new question
                await tracker.update_question_state(
                    detected_question,
                    QuestionState.IN_PROGRESS
                )
                state['questions_asked'].add(detected_question)
                state['current_question'] = detected_question
                
                # Schedule completion check (will be cancelled if new question starts)
                async def delayed_completion():
                    await asyncio.sleep(30)  # Wait for answer
                    if state['current_question'] == detected_question and \
                       detected_question not in state['questions_completed']:
                        await tracker.update_question_state(
                            detected_question,
                            QuestionState.COMPLETED
                        )
                        state['questions_completed'].add(detected_question)
                
                state['pending_completion'] = asyncio.create_task(delayed_completion())
    
    async def on_agent_speech_interrupted(msg):
        """Handle interrupted speech - minimal processing."""
        pass  # No action needed for interruptions
    
    return on_agent_speech_committed, on_agent_speech_interrupted


async def monitor_interview_completion(
    tracker: OptimizedQuestionTracker,
    questions: List[Dict],
    questions_asked: Set[int],
    questions_completed: Set[int],
    config: Optional[TrackerConfig] = None
) -> None:
    """
    Optimized completion monitor with reduced overhead.
    
    Key optimizations:
    - Single loop with state checks
    - Batched completion marking
    - Early exit conditions
    """
    config = config or TrackerConfig()
    
    try:
        start_time = asyncio.get_event_loop().time()
        check_interval = 10  # Check every 10 seconds instead of 5
        
        while len(questions_completed) < len(questions):
            await asyncio.sleep(check_interval)
            
            elapsed = asyncio.get_event_loop().time() - start_time
            
            # Check timeout
            if elapsed > config.completion_timeout:
                # Batch mark all remaining as completed
                remaining = questions_asked - questions_completed
                if remaining:
                    for q_num in remaining:
                        await tracker.update_question_state(q_num, QuestionState.COMPLETED)
                        questions_completed.add(q_num)
                break
            
            # Check if all asked (give time for final answer)
            if len(questions_asked) == len(questions):
                await asyncio.sleep(15)  # Final wait
                
                # Batch complete remaining
                remaining = questions_asked - questions_completed
                for q_num in remaining:
                    await tracker.update_question_state(q_num, QuestionState.COMPLETED)
                    questions_completed.add(q_num)
                break
        
        # Final sync
        await tracker.sync_state()
        logger.info(f"Interview complete. Asked: {len(questions_asked)}/{len(questions)}")
        
    except asyncio.CancelledError:
        logger.info("Completion monitor cancelled")
        raise
    except Exception as e:
        logger.error(f"Error in completion monitor: {e}", exc_info=True)