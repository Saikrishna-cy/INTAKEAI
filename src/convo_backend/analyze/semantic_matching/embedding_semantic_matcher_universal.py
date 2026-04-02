"""
Universal semantic matcher that can use either local or API-based embeddings.
Backward compatible with existing EmbeddingSemanticQuestionMatcher.
"""

import os
import re
import logging
import asyncio
from typing import List, Dict, Optional, Tuple
import numpy as np
from sentence_transformers import util
import torch

# Import our new embedding providers
from convo_backend.embeddings.factory import EmbeddingProviderFactory
from convo_backend.embeddings.config import EmbeddingConfig
from convo_backend.embeddings.providers.base import EmbeddingProvider

logger = logging.getLogger("universal-semantic-matcher")

# Pre-allocated executor reused across all sync→async bridge calls.
# Creating a new ThreadPoolExecutor per call spins up fresh threads each time
# and doesn't reap them immediately, leaving short-lived thread pools scattered
# in memory until GC runs. One shared executor avoids this entirely.
import concurrent.futures as _futures
_SYNC_BRIDGE_EXECUTOR = _futures.ThreadPoolExecutor(
    max_workers=2, thread_name_prefix="universal-matcher-bridge"
)


class UniversalSemanticQuestionMatcher:
    """
    Universal question matcher that can use different embedding providers.
    Backward compatible with EmbeddingSemanticQuestionMatcher.
    """
    
    def __init__(
        self, 
        questions: List[Dict], 
        similarity_threshold: float = 0.65,
        language_code: Optional[str] = None,
        questions_language_code: Optional[str] = None,
        provider: Optional[EmbeddingProvider] = None,
        precomputed_embeddings: Optional[List[List[float]]] = None,
    ):
        """
        Initialize the universal matcher.
        
        Args:
            questions: List of question dicts from database
            similarity_threshold: Minimum similarity score to consider a match
            language_code: Language code of the participant (what they'll speak)
            questions_language_code: Language code of the questions (study language)
            provider: Optional embedding provider (creates one if not provided)
        """
        self.questions = questions
        self.question_texts = [q.get('question', '') for q in questions]
        
        # Store language codes
        self._participant_lang = (language_code or 'en').strip().lower()
        self._questions_lang = (questions_language_code or self._participant_lang).strip().lower()
        
        # Detect cross-language scenario
        self._is_cross_language = self._participant_lang != self._questions_lang
        
        if self._is_cross_language:
            logger.info(f"Cross-language matching: Questions in '{self._questions_lang}', Participant speaks '{self._participant_lang}'")
        
        # Configure thresholds
        self._configure_thresholds(similarity_threshold)
        
        # Initialize embedding provider
        if provider is None:
            # Create provider based on environment configuration
            config = EmbeddingConfig.from_env()
            self.provider = EmbeddingProviderFactory.create_provider(config)
            self._owns_provider = True
        else:
            self.provider = provider
            self._owns_provider = False
        
        # Pre-compute question embeddings (done async in initialize)
        self.question_embeddings = None
        self._initialized = False
        self._precomputed_embeddings = precomputed_embeddings
        
        # Cache for agent speech embeddings
        self._embedding_cache = {}
        self._cache_size_limit = 100
        
        logger.info(f"Initialized universal matcher - Provider: {self.provider.get_provider_name()}, Cross-language: {self._is_cross_language}")
    
    def _configure_thresholds(self, base_threshold: float):
        """Configure thresholds based on language and provider."""
        
        # Check if we're using OpenAI (better quality, can use higher thresholds)
        provider_type = os.getenv("EMBEDDING_PROVIDER", "local")
        
        if provider_type in ["openai", "hybrid"]:
            # Note: With translation approach, cross-language scenarios are handled upstream
            # Questions are already translated to participant's language, so we use same-language thresholds
            if self._is_cross_language:
                # This case should be rare now - questions are pre-translated
                # But keep as fallback for cases where translation fails
                self.similarity_threshold = float(os.getenv('OPENAI_CROSS_LANG_THRESHOLD', '0.40'))
                self.gap_delta = float(os.getenv('OPENAI_CROSS_LANG_GAP_DELTA', '0.05'))
                logger.info(f"Using OpenAI cross-language thresholds (fallback): similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
            elif self._participant_lang == 'en':
                # Same-language English with OpenAI
                self.similarity_threshold = float(os.getenv('OPENAI_SIMILARITY_THRESHOLD', '0.50'))
                self.gap_delta = float(os.getenv('OPENAI_GAP_DELTA', '0.08'))
                logger.info(f"Using OpenAI English thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
            else:
                # Same-language non-English with OpenAI (e.g., French questions, French participant)
                # Based on production logs: French scores typically 0.43-0.50
                self.similarity_threshold = float(os.getenv('OPENAI_SIMILARITY_THRESHOLD_NON_EN', '0.46'))
                # French questions tend to score closer together, so use smaller gap
                self.gap_delta = float(os.getenv('OPENAI_GAP_DELTA_NON_EN', '0.05'))
                logger.info(f"Using OpenAI {self._participant_lang} thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
        
        elif self._is_cross_language:
            # Cross-language with local model
            self.similarity_threshold = float(os.getenv('CROSS_LANG_THRESHOLD', '0.40'))
            self.gap_delta = float(os.getenv('CROSS_LANG_GAP_DELTA', '0.05'))
            logger.info(f"Using cross-language thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
        
        else:
            # Same-language with local model
            if self._participant_lang == 'en':
                self.similarity_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD', base_threshold))
                self.gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA', '0.07'))
            else:
                # Non-English same-language
                self.similarity_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', '0.46'))
                self.gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA_NON_EN', '0.05'))
            logger.info(f"Using same-language thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
        
        # Determine if we should apply English-specific bonuses
        self._apply_structural_bonuses = (
            not self._is_cross_language and 
            self._participant_lang == 'en' and
            provider_type == "local"  # Only for local model
        )
    
    async def initialize(self):
        """Initialize the provider and pre-compute question embeddings."""
        if self._initialized:
            return
        
        # Initialize provider (cheap) and use precomputed if available
        try:
            await self.provider.initialize()
        except Exception:
            # Provider init can be skipped if we only use precomputed
            pass

        # Pre-compute question embeddings
        logger.info(f"Preparing embeddings for {len(self.questions)} questions")

        if self._precomputed_embeddings and len(self._precomputed_embeddings) == len(self.questions):
            logger.info("Using precomputed embeddings from cache")
            self.question_embeddings = torch.tensor(np.array(self._precomputed_embeddings))
        else:
            if self.question_texts:
                question_embeddings_list = await self.provider.embed_batch(self.question_texts)
                # Convert to tensor for compatibility
                self.question_embeddings = torch.tensor(np.array(question_embeddings_list))
            else:
                self.question_embeddings = torch.tensor([])
        
        self._initialized = True
        logger.info("Universal matcher initialization complete")
    
    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Check if the agent's speech contains any of the questions.
        Synchronous method for backward compatibility.
        
        Args:
            agent_speech: The agent's speech to analyze
            
        Returns:
            Question number (1-indexed) if found, None otherwise
        """
        # Run async method in sync context
        loop = None
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            # No running loop, create one
            return asyncio.run(self.find_question_in_speech_async(agent_speech))
        
        # Already in async context, run in thread using the shared executor
        future = _SYNC_BRIDGE_EXECUTOR.submit(asyncio.run, self.find_question_in_speech_async(agent_speech))
        return future.result()
    
    async def find_question_in_speech_async(
        self,
        agent_speech: str,
        exclude_indices: Optional[set] = None,
    ) -> Optional[int]:
        """
        Async version of find_question_in_speech.

        Args:
            agent_speech: The agent's speech to analyze
            exclude_indices: Optional set of 1-indexed question numbers to skip
                             (used for smart-skip — already-answered questions)

        Returns:
            Question number (1-indexed) if found, None otherwise
        """
        if not agent_speech or not agent_speech.strip():
            return None

        # Initialize if needed
        if not self._initialized:
            await self.initialize()

        # Check for explicit question markers
        explicit = self._check_explicit_question_marker(agent_speech)
        if explicit:
            if exclude_indices and explicit in exclude_indices:
                logger.debug(f"Explicit marker Q{explicit} excluded by exclude_indices")
            else:
                logger.info(f"Explicit question marker found: Q{explicit}")
                return explicit

        # Get embedding for agent speech
        agent_embedding = await self._get_embedding_async(agent_speech)
        agent_embedding_tensor = torch.tensor(agent_embedding)

        # Compute cosine similarities
        similarities = util.pytorch_cos_sim(agent_embedding_tensor, self.question_embeddings)[0]

        # Find best match (honouring exclude_indices)
        best_score = float('-inf')
        best_match = None
        adjusted = []

        for idx, score in enumerate(similarities, 1):
            if exclude_indices and idx in exclude_indices:
                continue
            score_value = score.item()
            bonus = 0.0

            # Apply structural bonuses if configured
            if self._apply_structural_bonuses:
                bonus = self._calculate_structural_bonus(agent_speech, self.question_texts[idx-1])

            adjusted_score = score_value + bonus
            adjusted.append((idx, adjusted_score))

            logger.debug(f"Q{idx} - Score: {score_value:.3f}, Bonus: {bonus:.3f}, Total: {adjusted_score:.3f}")

            if adjusted_score > best_score:
                best_score = adjusted_score
                best_match = idx

        if not adjusted:
            return None

        # Gap check
        top_two = sorted(adjusted, key=lambda x: x[1], reverse=True)[:2]
        gap_ok = True
        if len(top_two) == 2:
            gap = top_two[0][1] - top_two[1][1]
            gap_ok = gap >= self.gap_delta
            if not gap_ok:
                logger.debug(f"Gap check failed: {gap:.3f} < {self.gap_delta:.3f}")

        # Check threshold and gap
        if best_score >= self.similarity_threshold and gap_ok:
            logger.info(f"Match found: Q{best_match} (score: {best_score:.3f})")
            return best_match
        else:
            if best_score < self.similarity_threshold:
                logger.debug(f"No match. Score too low: {best_score:.3f} < threshold {self.similarity_threshold:.3f}")
            elif not gap_ok:
                logger.debug(f"No match. Score {best_score:.3f} passes threshold {self.similarity_threshold:.3f}, but gap check failed")
            return None

    async def detect_answered_questions(
        self,
        user_text: str,
        exclude_indices: Optional[set] = None,
        threshold: float = 0.55,
    ) -> set:
        """Check if user's answer implicitly covers any upcoming questions.

        Returns ALL questions above threshold — no gap check (user answers can
        cover multiple questions simultaneously).

        Args:
            user_text: The participant's spoken response
            exclude_indices: 1-indexed question numbers to skip
            threshold: Minimum adjusted similarity score

        Returns:
            Set of 1-indexed question numbers the user already answered
        """
        if not user_text or not user_text.strip():
            return set()

        if not self._initialized:
            await self.initialize()

        user_embedding = await self._get_embedding_async(user_text)
        user_embedding_tensor = torch.tensor(user_embedding)
        similarities = util.pytorch_cos_sim(user_embedding_tensor, self.question_embeddings)[0]

        answered = set()
        for idx, score in enumerate(similarities, 1):
            if exclude_indices and idx in exclude_indices:
                continue
            score_value = score.item()
            bonus = (
                self._calculate_structural_bonus(user_text, self.question_texts[idx - 1])
                if self._apply_structural_bonuses
                else 0.0
            )
            adjusted_score = score_value + bonus
            logger.debug(f"[SmartSkip] Q{idx} user-answer score: {adjusted_score:.3f} (threshold {threshold:.3f})")
            if adjusted_score >= threshold:
                answered.add(idx)
                logger.info(f"[SmartSkip] Q{idx} covered by user answer (score: {adjusted_score:.3f})")

        return answered

    def _check_explicit_question_marker(self, agent_speech: str) -> Optional[int]:
        """Check for explicit question markers."""
        speech_lower = agent_speech.lower()
        
        patterns = [
            r"question (\d+)",
            r"question number (\d+)",
            r"(\d+)(?:st|nd|rd|th) question",
            r"q(\d+)",
            r"frage (\d+)",  # German
            r"pregunta (\d+)",  # Spanish
            r"question (\d+)",  # French uses same word
        ]
        
        for pattern in patterns:
            match = re.search(pattern, speech_lower)
            if match:
                q_num = int(match.group(1))
                if 1 <= q_num <= len(self.questions):
                    return q_num
        
        return None
    
    async def _get_embedding_async(self, text: str) -> np.ndarray:
        """Get or compute embedding for text with caching."""
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        
        embedding = await self.provider.embed_text(text)
        
        # Update cache with size limit
        if len(self._embedding_cache) >= self._cache_size_limit:
            self._embedding_cache.pop(next(iter(self._embedding_cache)))
        
        self._embedding_cache[text] = embedding
        return embedding
    
    def _calculate_structural_bonus(self, agent_speech: str, question: str) -> float:
        """Calculate bonus based on structural similarities (English only)."""
        if not self._apply_structural_bonuses:
            return 0.0
        
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        bonus = 0.0
        
        # English-specific patterns
        if "one word" in question_lower and ("one word" in agent_lower or "single word" in agent_lower):
            bonus += 0.15
        
        if "compare" in question_lower and ("compare" in agent_lower or "comparison" in agent_lower):
            bonus += 0.10
        
        if ("suggest" in question_lower or "improve" in question_lower) and \
           ("suggest" in agent_lower or "improve" in agent_lower or "recommend" in agent_lower):
            bonus += 0.10
        
        return bonus
    
    def get_debug_info(self, agent_speech: str) -> Dict:
        """Get debug information (synchronous for compatibility)."""
        # Run async version synchronously
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.get_debug_info_async(agent_speech))
        
        future = _SYNC_BRIDGE_EXECUTOR.submit(asyncio.run, self.get_debug_info_async(agent_speech))
        return future.result()
    
    async def get_debug_info_async(self, agent_speech: str) -> Dict:
        """Get detailed debugging information."""
        if not agent_speech or not agent_speech.strip():
            return {"error": "Empty speech"}
        
        if not self._initialized:
            await self.initialize()
        
        # Get embedding and similarities
        agent_embedding = await self._get_embedding_async(agent_speech)
        agent_embedding_tensor = torch.tensor(agent_embedding)
        similarities = util.pytorch_cos_sim(agent_embedding_tensor, self.question_embeddings)[0]
        
        # Create debug info
        debug_info = {
            "provider": self.provider.get_provider_name(),
            "participant_language": self._participant_lang,
            "questions_language": self._questions_lang,
            "is_cross_language": self._is_cross_language,
            "threshold": self.similarity_threshold,
            "gap_delta": self.gap_delta,
            "speech": agent_speech[:100] + "..." if len(agent_speech) > 100 else agent_speech,
            "similarities": []
        }
        
        # Add similarity scores
        for idx, score in enumerate(similarities, 1):
            score_value = score.item()
            bonus = 0.0
            if self._apply_structural_bonuses:
                bonus = self._calculate_structural_bonus(agent_speech, self.question_texts[idx-1])
            
            debug_info["similarities"].append({
                "question_num": idx,
                "question_text": self.question_texts[idx-1][:50] + "...",
                "base_score": round(score_value, 4),
                "bonus": round(bonus, 4),
                "total_score": round(score_value + bonus, 4),
                "matches_threshold": (score_value + bonus) >= self.similarity_threshold
            })
        
        # Sort by total score
        debug_info["similarities"].sort(key=lambda x: x["total_score"], reverse=True)
        
        return debug_info
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """Detect follow-up questions (simplified for now)."""
        if not agent_speech or len(agent_speech.strip()) < 10:
            return False
        
        speech_lower = agent_speech.lower().strip()
        
        # Simple pattern matching for follow-ups
        follow_up_patterns = [
            "can you tell me more",
            "could you elaborate",
            "why do you think",
            "what makes you say",
            "pourquoi pensez-vous",  # French
            "können sie mehr",  # German
        ]
        
        return any(pattern in speech_lower for pattern in follow_up_patterns)
    
    async def close(self):
        """Clean up resources."""
        if self._owns_provider and self.provider:
            await self.provider.close()
        self._embedding_cache.clear()
        self._initialized = False

    async def add_dynamic_question(self, question_text: str, question_index: int) -> None:
        """Register a dynamically-inserted question for embedding-based detection."""
        if not question_text:
            return
        self.questions.append({"question": question_text, "_dynamic_index": question_index})
        self.question_texts.append(question_text)
        new_emb_np = await self._get_embedding_async(question_text)  # numpy array
        new_emb = torch.tensor(np.array(new_emb_np)).unsqueeze(0)    # (1, hidden_dim)
        if self.question_embeddings is None or self.question_embeddings.shape[0] == 0:
            self.question_embeddings = new_emb
        else:
            self.question_embeddings = torch.cat([self.question_embeddings, new_emb], dim=0)
        logger.debug(f"[Matcher] Registered dynamic Q{question_index}: '{question_text[:60]}'")
