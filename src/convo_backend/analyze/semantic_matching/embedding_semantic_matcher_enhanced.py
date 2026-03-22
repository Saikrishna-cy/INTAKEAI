"""
Enhanced semantic matching with proper cross-language support.
This version properly handles cases where study questions are in a different language
than the participant's selected language.
"""

import re
import logging
import os
from typing import List, Dict, Optional, Tuple
import numpy as np
from sentence_transformers import SentenceTransformer, util
import threading
import torch

logger = logging.getLogger("embedding-semantic-matcher-enhanced")

# Lightweight in-process cache so the sentence-transformer model is loaded once
_MODEL_CACHE: Dict[str, SentenceTransformer] = {}
_MODEL_LOCK = threading.Lock()

def _get_or_load_model(model_name: str) -> SentenceTransformer:
    """Get a shared SentenceTransformer instance for a model name.

    Ensures heavy weights are loaded only once per process to reduce
    memory and startup time. Thread-safe.
    """
    with _MODEL_LOCK:
        if model_name in _MODEL_CACHE:
            return _MODEL_CACHE[model_name]
        model = SentenceTransformer(model_name)
        _MODEL_CACHE[model_name] = model
        return model

def preload_model(model_name: Optional[str] = None) -> SentenceTransformer:
    """Preload the model into process cache (sync). Safe to call multiple times."""
    name = model_name or os.getenv('QUESTION_MATCHER_MODEL', 'paraphrase-multilingual-MiniLM-L12-v2')
    return _get_or_load_model(name)


class EmbeddingSemanticQuestionMatcher:
    """
    Enhanced question matcher with proper cross-language support.
    Detects and handles scenarios where questions and participant speech are in different languages.
    """
    
    def __init__(self, questions: List[Dict], similarity_threshold: float = 0.55,
                 language_code: Optional[str] = None, 
                 questions_language_code: Optional[str] = None):
        """
        Initialize the matcher with questions from database.
        
        Args:
            questions: List of question dicts from database
            similarity_threshold: Minimum similarity score to consider a match
            language_code: Language code of the participant (what they'll speak)
            questions_language_code: Language code of the questions (study language)
        """
        self.questions = questions
        self.question_texts = [q.get('question', '') for q in questions]
        
        # Store both language codes
        self._participant_lang = (language_code or 'en').strip().lower()
        self._questions_lang = (questions_language_code or self._participant_lang).strip().lower()
        
        # Detect cross-language scenario
        self._is_cross_language = self._participant_lang != self._questions_lang
        
        if self._is_cross_language:
            logger.info(f"Cross-language matching detected: Questions in '{self._questions_lang}', Participant speaks '{self._participant_lang}'")
        
        # Configure thresholds based on matching scenario
        self._configure_thresholds(similarity_threshold)
        
        # Initialize the multilingual model
        model_name = os.getenv('QUESTION_MATCHER_MODEL', 'paraphrase-multilingual-MiniLM-L12-v2')
        logger.info(f"Loading sentence embedding model: {model_name}")
        self.model = _get_or_load_model(model_name)
        
        # Pre-compute embeddings for all questions
        logger.info(f"Computing question embeddings for {len(questions)} questions in '{self._questions_lang}'")
        self.question_embeddings = self.model.encode(
            self.question_texts, 
            convert_to_tensor=True,
            show_progress_bar=False
        )
        
        # Cache for agent speech embeddings
        self._embedding_cache = {}
        self._cache_size_limit = 100
        
        logger.info(f"Initialized matcher - Cross-language: {self._is_cross_language}, Threshold: {self.similarity_threshold:.2f}")
    
    def _configure_thresholds(self, base_threshold: float):
        """Configure thresholds based on language matching scenario."""
        
        if self._is_cross_language:
            # Cross-language matching needs lower thresholds
            # Based on testing, cross-language similarities are typically 0.15-0.30 lower
            # Our tests show German->English matches range from 0.45 to 0.94
            self.similarity_threshold = float(os.getenv('CROSS_LANG_THRESHOLD', '0.40'))
            # Disable gap check for cross-language - similar questions get similar scores
            self.gap_delta = float(os.getenv('CROSS_LANG_GAP_DELTA', '0.05'))
            logger.info(f"Using cross-language thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
        else:
            # Same-language matching
            if self._participant_lang == 'en':
                # English same-language
                self.similarity_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD', base_threshold))
                self.gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA', '0.07'))
            else:
                # Non-English same-language (French, German, etc.)
                # Set to 0.46 to catch real questions embedded in agent intros
                # Agent intros with questions score ~0.465, direct questions score 0.75+
                self.similarity_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', '0.46'))
                # Increased gap delta to reduce false positives when questions have similar themes
                self.gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA_NON_EN', '0.05'))
            logger.info(f"Using same-language thresholds: similarity={self.similarity_threshold:.2f}, gap={self.gap_delta:.2f}")
        
        # Determine if we should apply English-specific bonuses
        # Only apply when BOTH questions and speech are in English
        self._apply_structural_bonuses = (
            not self._is_cross_language and 
            self._participant_lang == 'en'
        )
    
    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Check if the agent's speech contains any of the questions.
        Returns the question number (1-indexed) if found, None otherwise.
        """
        if not agent_speech or not agent_speech.strip():
            return None
        
        # Check for explicit question markers (works in any language)
        explicit = self._check_explicit_question_marker(agent_speech)
        if explicit:
            logger.info(f"Explicit question marker found: Q{explicit}")
            return explicit
        
        # Get embedding for the agent's speech
        agent_embedding = self._get_embedding(agent_speech)
        
        # Compute cosine similarities with all questions
        similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
        
        # Find the best match with optional structural bonuses
        best_score = float('-inf')
        best_match = None
        adjusted: List[Tuple[int, float]] = []
        
        for idx, score in enumerate(similarities, 1):
            score_value = score.item()
            bonus = 0.0
            
            # Only apply bonuses for same-language English
            if self._apply_structural_bonuses:
                bonus = self._calculate_structural_bonus(agent_speech, self.question_texts[idx-1])
            
            adjusted_score = score_value + bonus
            adjusted.append((idx, adjusted_score))
            
            if self._is_cross_language:
                logger.debug(f"Q{idx} - Cross-lang similarity: {score_value:.3f}")
            else:
                logger.debug(f"Q{idx} - Base: {score_value:.3f}, Bonus: {bonus:.3f}, Total: {adjusted_score:.3f}")
            
            if adjusted_score > best_score:
                best_score = adjusted_score
                best_match = idx
        
        # Gap check to reduce false positives
        top_two = sorted(adjusted, key=lambda x: x[1], reverse=True)[:2]
        gap_ok = True
        if len(top_two) == 2:
            gap = top_two[0][1] - top_two[1][1]
            gap_ok = gap >= self.gap_delta
            if not gap_ok:
                logger.debug(f"Gap check failed: {gap:.3f} < {self.gap_delta:.3f}")
        
        # Check if best match meets threshold and gap requirement
        if best_score >= self.similarity_threshold and gap_ok:
            logger.info(f"Match found: Q{best_match} (score: {best_score:.3f}, cross-lang: {self._is_cross_language})")
            return best_match
        else:
            logger.debug(f"No match. Best: {best_score:.3f} < threshold {self.similarity_threshold:.3f}")
            return None

    async def find_question_in_speech_async(
        self,
        agent_speech: str,
        exclude_indices: Optional[set] = None,
    ) -> Optional[int]:
        """Async wrapper around find_question_in_speech that honours exclude_indices.

        The enhanced matcher uses a CPU-bound local model, so the actual matching
        is synchronous, but exposing an async interface keeps callers consistent
        with the universal matcher's async API.

        Args:
            agent_speech: The agent's speech to analyze
            exclude_indices: Optional set of 1-indexed question numbers to skip

        Returns:
            Question number (1-indexed) if found, None otherwise
        """
        if not agent_speech or not agent_speech.strip():
            return None

        # Honour exclude_indices — run full matching then filter
        if exclude_indices:
            # Check explicit marker with exclusion
            explicit = self._check_explicit_question_marker(agent_speech)
            if explicit and explicit not in exclude_indices:
                logger.info(f"Explicit question marker found: Q{explicit}")
                return explicit

            # Run semantic matching with excluded indices filtered out
            agent_embedding = self._get_embedding(agent_speech)
            similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
            best_score = float('-inf')
            best_match = None
            adjusted: List[Tuple[int, float]] = []
            for idx, score in enumerate(similarities, 1):
                if idx in exclude_indices:
                    continue
                score_value = score.item()
                bonus = self._calculate_structural_bonus(agent_speech, self.question_texts[idx-1]) if self._apply_structural_bonuses else 0.0
                adjusted_score = score_value + bonus
                adjusted.append((idx, adjusted_score))
                if adjusted_score > best_score:
                    best_score = adjusted_score
                    best_match = idx

            if not adjusted:
                return None
            top_two = sorted(adjusted, key=lambda x: x[1], reverse=True)[:2]
            gap_ok = True
            if len(top_two) == 2:
                gap_ok = (top_two[0][1] - top_two[1][1]) >= self.gap_delta
            effective_threshold = 0.40 if len(adjusted) == 1 else self.similarity_threshold
            if best_score >= effective_threshold and gap_ok:
                if len(adjusted) == 1 and best_score < self.similarity_threshold:
                    logger.info(f"Single-candidate match Q{best_match} via relaxed threshold (score: {best_score:.3f})")
                return best_match
            logger.debug(f"No match (async). Best: {best_score:.3f} < threshold {effective_threshold:.3f}")
            return None

        # No exclusions — delegate to sync implementation
        return self.find_question_in_speech(agent_speech)

    async def detect_answered_questions(
        self,
        user_text: str,
        exclude_indices: Optional[set] = None,
        threshold: float = 0.55,
    ) -> set:
        """Check if user's answer implicitly covers any upcoming questions.

        Unlike find_question_in_speech_async (which finds the ONE question being
        asked by the agent), this method returns ALL questions whose content is
        semantically covered by the user's answer. No gap check is applied because
        a user can legitimately answer multiple questions in one response.

        Args:
            user_text: The participant's spoken response
            exclude_indices: 1-indexed question numbers to skip (already asked,
                             already skipped, or the currently active question)
            threshold: Minimum adjusted similarity score to consider covered
                       (caller supplies this; typically SMART_SKIP_THRESHOLD=0.55)

        Returns:
            Set of 1-indexed question numbers the user already answered
        """
        if not user_text or not user_text.strip():
            return set()

        user_embedding = self._get_embedding(user_text)
        similarities = util.pytorch_cos_sim(user_embedding, self.question_embeddings)[0]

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
        """Check for explicit question markers that work across languages."""
        speech_lower = agent_speech.lower()
        
        # Numeric patterns work across languages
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
    
    def _get_embedding(self, text: str) -> torch.Tensor:
        """Get or compute embedding for text with caching."""
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        
        embedding = self.model.encode(
            text, 
            convert_to_tensor=True,
            show_progress_bar=False
        )
        
        # Update cache with size limit
        if len(self._embedding_cache) >= self._cache_size_limit:
            self._embedding_cache.pop(next(iter(self._embedding_cache)))
        
        self._embedding_cache[text] = embedding
        return embedding
    
    def _calculate_structural_bonus(self, agent_speech: str, question: str) -> float:
        """
        Calculate bonus score based on structural similarities.
        Only applied for same-language English matching.
        """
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
        
        if "initial" in question_lower and "initial" in agent_lower:
            bonus += 0.08
        
        if "final" in question_lower and ("final" in agent_lower or "last" in agent_lower):
            bonus += 0.08
        
        return bonus
    
    def get_debug_info(self, agent_speech: str) -> Dict:
        """
        Get detailed debugging information for a given speech.
        Useful for diagnosing why questions aren't matching.
        """
        if not agent_speech or not agent_speech.strip():
            return {"error": "Empty speech"}
        
        # Get embedding and similarities
        agent_embedding = self._get_embedding(agent_speech)
        similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
        
        # Create detailed results
        debug_info = {
            "participant_language": self._participant_lang,
            "questions_language": self._questions_lang,
            "is_cross_language": self._is_cross_language,
            "threshold": self.similarity_threshold,
            "gap_delta": self.gap_delta,
            "speech": agent_speech[:100] + "..." if len(agent_speech) > 100 else agent_speech,
            "similarities": []
        }
        
        # Add similarity scores for each question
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
        
        # Add recommendation
        top_score = debug_info["similarities"][0]["total_score"]
        if top_score < self.similarity_threshold:
            debug_info["recommendation"] = f"No match. Best score {top_score:.3f} < threshold {self.similarity_threshold:.3f}. " + \
                ("Consider lowering CROSS_LANG_THRESHOLD env var." if self._is_cross_language else "Consider lowering threshold.")
        else:
            debug_info["recommendation"] = f"Match found: Q{debug_info['similarities'][0]['question_num']}"
        
        return debug_info
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Detect if the agent's speech is a follow-up question.
        Works across languages using semantic similarity.
        """
        if not agent_speech or len(agent_speech.strip()) < 10:
            return False
        
        speech_lower = agent_speech.lower().strip()
        
        # Universal follow-up patterns
        if speech_lower.startswith(("?", "...")):
            return True
        
        # Cross-language follow-up templates
        follow_up_templates = [
            "Can you tell me more about that?",
            "Could you elaborate on that?",
            "Why do you think that?",
            "What makes you say that?",
            "Können Sie mehr dazu sagen?",  # German
            "Pourquoi pensez-vous cela?",  # French
            "¿Puedes contarme más?",  # Spanish
        ]
        
        # Use semantic similarity for follow-up detection
        speech_embedding = self._get_embedding(agent_speech)
        template_embeddings = self.model.encode(follow_up_templates, convert_to_tensor=True)
        
        similarities = util.pytorch_cos_sim(speech_embedding, template_embeddings)[0]
        max_similarity = torch.max(similarities).item()
        
        # Lower threshold for follow-up detection
        follow_up_threshold = 0.65 if not self._is_cross_language else 0.55
        
        if max_similarity > follow_up_threshold:
            logger.debug(f"Follow-up detected via semantic similarity: {max_similarity:.3f}")
            return True

        return False

    def add_dynamic_question(self, question_text: str, question_index: int) -> None:
        """Register a dynamically-inserted question for embedding-based detection."""
        if not question_text:
            return
        self.questions.append({"question": question_text, "_dynamic_index": question_index})
        self.question_texts.append(question_text)
        new_emb = self._get_embedding(question_text).unsqueeze(0)  # (1, hidden_dim)
        if self.question_embeddings is None or self.question_embeddings.shape[0] == 0:
            self.question_embeddings = new_emb
        else:
            self.question_embeddings = torch.cat([self.question_embeddings, new_emb], dim=0)
        logger.debug(f"[Matcher] Registered dynamic Q{question_index}: '{question_text[:60]}'")