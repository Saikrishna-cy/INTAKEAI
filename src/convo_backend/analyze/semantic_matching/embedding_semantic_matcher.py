"""
Advanced semantic matching using sentence embeddings for high accuracy question detection.
Uses Sentence-BERT for semantic similarity matching.
"""

import re
import logging
import os
from typing import List, Dict, Optional, Tuple
import numpy as np
from sentence_transformers import SentenceTransformer, util
import threading
import torch

logger = logging.getLogger("embedding-semantic-matcher")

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
    Advanced question matcher using sentence embeddings for semantic similarity.
    Achieves higher accuracy by understanding semantic meaning rather than keyword matching.
    """
    
    def __init__(self, questions: List[Dict], similarity_threshold: float = 0.65, language_code: Optional[str] = None):
        """
        Initialize the matcher with questions from database.
        
        Args:
            questions: List of question dicts from database
            similarity_threshold: Minimum similarity score to consider a match (0.65 recommended for embeddings)
        """
        self.questions = questions
        # Configurable thresholds (env overrides)
        try:
            self.similarity_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD', similarity_threshold))
        except Exception:
            self.similarity_threshold = similarity_threshold
        # Optional lower threshold for non-English languages (tunable)
        try:
            self.non_en_threshold = float(os.getenv('QUESTION_MATCHER_THRESHOLD_NON_EN', '0.56'))
        except Exception:
            self.non_en_threshold = 0.56
        try:
            self.gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA', '0.07'))
        except Exception:
            self.gap_delta = 0.07
        try:
            self.non_en_gap_delta = float(os.getenv('QUESTION_MATCHER_GAP_DELTA_NON_EN', '0.02'))
        except Exception:
            self.non_en_gap_delta = 0.02
        # Languages where we apply English-centric bonuses/patterns (default: en)
        self.apply_bonuses_langs = set([lang.strip().lower() for lang in os.getenv('QUESTION_MATCHER_APPLY_EN_BONUSES_LANGS', 'en').split(',') if lang.strip()])
        self.question_texts = [q.get('question', '') for q in questions]
        
        # Initialize the sentence transformer model
        # Using a smaller, faster model that still provides good accuracy
        model_name = os.getenv('QUESTION_MATCHER_MODEL', 'paraphrase-multilingual-MiniLM-L12-v2')
        logger.info(f"Loading sentence embedding model: {model_name}")
        # Use shared, cached model to avoid repeated heavy loads
        self.model = _get_or_load_model(model_name)
        
        # Pre-compute embeddings for all questions
        logger.info("Computing question embeddings...")
        self.question_embeddings = self.model.encode(
            self.question_texts, 
            convert_to_tensor=True,
            show_progress_bar=False
        )
        
        # Cache for agent speech embeddings to avoid recomputation
        self._embedding_cache = {}
        self._cache_size_limit = 100
        
        logger.info(f"Initialized with {len(questions)} questions")
        
        # Language hint from caller (authoritative if provided)
        self._lang_hint = (language_code or '').strip().lower() or None

        # Optional language detection (best-effort)
        self._lang_detector = None
        try:
            from langdetect import detect  # type: ignore
            self._lang_detector = detect
            logger.info("Language detection enabled (langdetect)")
        except Exception:
            logger.info("Language detection not available; proceeding without it")
        
    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Determine which question (if any) the agent is asking using semantic embeddings.
        
        Args:
            agent_speech: The agent's spoken text
            
        Returns:
            Question number (1-indexed) if found, None otherwise
        """
        if not agent_speech or not agent_speech.strip():
            return None
            
        agent_lower = agent_speech.lower()

        # Detect language (best-effort)
        lang = self._lang_hint or 'unknown'
        if not lang and self._lang_detector:
            try:
                lang = self._lang_detector(agent_speech) or 'unknown'
            except Exception:
                lang = 'unknown'

        # Check for explicit question markers (English-only patterns) when applicable
        if lang in self.apply_bonuses_langs or (lang == 'unknown' and 'en' in self.apply_bonuses_langs):
            explicit_patterns = [
                (r"question (?:number )?(\d+)", lambda m: int(m.group(1))),
                (r"(\d+)(?:st|nd|rd|th) question", lambda m: int(m.group(1))),
            ]
            for pattern, extractor in explicit_patterns:
                match = re.search(pattern, agent_lower)
                if match:
                    q_num = extractor(match)
                    if 1 <= q_num <= len(self.questions):
                        logger.info(f"Found explicit question marker: Q{q_num} (lang={lang})")
                        return q_num
        
        # Get or compute embedding for agent speech
        agent_embedding = self._get_embedding(agent_speech)
        
        # Compute cosine similarities with all questions
        similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
        
        # Find the best match with optional English-only bonuses
        best_score = float('-inf')
        best_match = None
        adjusted: List[Tuple[int, float]] = []
        for idx, score in enumerate(similarities, 1):
            score_value = score.item()
            bonus = 0.0
            if lang in self.apply_bonuses_langs:
                bonus = self._calculate_structural_bonus(agent_speech, self.question_texts[idx-1])
            adjusted_score = score_value + bonus
            adjusted.append((idx, adjusted_score))
            logger.debug(f"Q{idx} - Base: {score_value:.3f}, Bonus: {bonus:.3f}, Total: {adjusted_score:.3f}, lang={lang}")
            if adjusted_score > best_score:
                best_score = adjusted_score
                best_match = idx

        # Gap check to reduce false positives across languages
        top_two = sorted(adjusted, key=lambda x: x[1], reverse=True)[:2]
        gap_ok = True
        if len(top_two) == 2:
            gap = top_two[0][1] - top_two[1][1]
            gap_required = self.gap_delta if (lang in self.apply_bonuses_langs or lang == 'en') else self.non_en_gap_delta
            gap_ok = gap >= gap_required
        
        # Use language-aware thresholds
        lang_threshold = self.similarity_threshold if (lang in self.apply_bonuses_langs or lang == 'en') else self.non_en_threshold
        # Check if best match meets threshold and gap requirement
        if best_score >= lang_threshold and gap_ok:
            logger.info(f"Semantic match found: Q{best_match} (score: {best_score:.3f}, lang={lang})")
            return best_match
        else:
            logger.debug(f"No match found. Best: {best_score:.3f} < thr {lang_threshold} or gap failed (lang={lang})")
            return None
    
    def _get_embedding(self, text: str) -> torch.Tensor:
        """Get or compute embedding for text with caching."""
        # Check cache
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        
        # Compute embedding
        embedding = self.model.encode(
            text, 
            convert_to_tensor=True,
            show_progress_bar=False
        )
        
        # Update cache (with size limit)
        if len(self._embedding_cache) >= self._cache_size_limit:
            # Remove oldest entry (simple FIFO)
            self._embedding_cache.pop(next(iter(self._embedding_cache)))
        
        self._embedding_cache[text] = embedding
        return embedding

    def get_similarity_scores_for_indices(self, agent_speech: str, indices: List[int]) -> List[Tuple[int, float]]:
        """
        Compute similarity scores only for a subset of question indices (1-indexed).
        Returns list of (question_number, score) sorted by score desc.
        """
        if not agent_speech or not agent_speech.strip() or not indices:
            return []
        # Convert to 0-indexed unique valid indices within range
        valid = sorted({i-1 for i in indices if 1 <= i <= len(self.question_texts)})
        if not valid:
            return []
        agent_embedding = self._get_embedding(agent_speech)
        # Select subset of question embeddings
        subset = torch.stack([self.question_embeddings[i] for i in valid]) if len(valid) > 1 else self.question_embeddings[valid[0]].unsqueeze(0)
        similarities = util.pytorch_cos_sim(agent_embedding, subset)[0]
        scores: List[Tuple[int, float]] = []
        for idx_in_subset, score in enumerate(similarities, 0):
            q_num = valid[idx_in_subset] + 1
            scores.append((q_num, score.item()))
        return sorted(scores, key=lambda x: x[1], reverse=True)
    
    def _calculate_structural_bonus(self, agent_speech: str, question: str) -> float:
        """
        Calculate bonus score based on structural similarities.
        This helps when the model paraphrases but keeps key structural elements.
        """
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        bonus = 0.0
        
        # Bonus for "one word" questions (very distinctive)
        if "one word" in question_lower and ("one word" in agent_lower or "single word" in agent_lower):
            bonus += 0.15
        
        # Bonus for comparison questions
        if "compare" in question_lower and ("compare" in agent_lower or "comparison" in agent_lower or "versus" in agent_lower):
            bonus += 0.10
        
        # Bonus for suggestion/improvement questions
        if ("suggest" in question_lower or "improve" in question_lower) and \
           ("suggest" in agent_lower or "improve" in agent_lower or "recommend" in agent_lower):
            bonus += 0.10
        
        # Bonus for initial/first questions
        if ("initial" in question_lower or "first" in question_lower) and \
           ("initial" in agent_lower or "first" in agent_lower or "begin" in agent_lower):
            bonus += 0.10
        
        # Bonus for choice questions (either/or)
        if " or " in question_lower and " or " in agent_lower:
            bonus += 0.08
        
        # Bonus for rating/scale questions
        if ("scale" in question_lower or "rate" in question_lower or "rating" in question_lower) and \
           ("scale" in agent_lower or "rate" in agent_lower or "rating" in agent_lower):
            bonus += 0.10
            
        # Bonus for frequency questions (daily, weekly, etc.)
        frequency_words = ["daily", "weekly", "monthly", "occasionally", "often", "frequently"]
        if any(word in question_lower for word in frequency_words) and \
           any(word in agent_lower for word in frequency_words):
            bonus += 0.10
        
        return bonus
    
    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Determine if the agent's speech is a follow-up question.
        Uses both pattern matching and semantic analysis.
        """
        if not agent_speech or not agent_speech.strip():
            return False
            
        agent_lower = agent_speech.lower()
        
        # Quick pattern-based detection for common follow-ups
        follow_up_patterns = [
            # Elaboration requests
            r"tell me more",
            r"could you (elaborate|explain|describe|expand|clarify)",
            r"can you (elaborate|explain|describe|expand|clarify)",
            r"more (details|about|on that|specifically)",
            r"go into more detail",
            
            # Clarification
            r"what do you mean",
            r"when you (say|said|mentioned)",
            r"you (mentioned|said|stated)",
            r"to clarify",
            r"just to (clarify|confirm|understand)",
            
            # Examples and specifics
            r"for (example|instance)",
            r"such as",
            r"like what",
            r"can you give (me |us )?(an example|examples)",
            
            # Acknowledgments and continuations
            r"^(oh|ah|hmm|okay|alright|right|i see|got it|understood)",
            r"^(interesting|fascinating|cool|great|good to know)",
            r"thanks for (sharing|that|explaining|clarifying)",
            r"thank you for",
            r"appreciate (that|you|your)",
            
            # Follow-up indicators
            r"(anything|something) else",
            r"what else",
            r"besides that",
            r"other than that",
            r"(and|but) what about",
            r"how about",
            
            # Comfort phrases
            r"no (worries|problem|rush)",
            r"take your time",
            r"whenever you're ready",
            r"that's (fine|okay|alright)",
        ]
        
        # Check patterns
        for pattern in follow_up_patterns:
            if re.search(pattern, agent_lower):
                logger.debug(f"Detected follow-up pattern: {pattern}")
                return True
        
        # Length-based heuristic for very short responses
        word_count = len(agent_lower.split())
        if word_count <= 5:
            # Very short utterances are often follow-ups
            short_indicators = ['i see', 'oh', 'okay', 'alright', 'interesting', 'cool', 
                              'great', 'thanks', 'got it', 'understood', 'right']
            if any(phrase in agent_lower for phrase in short_indicators):
                logger.debug("Detected short follow-up response")
                return True
        
        # Semantic check: Compare against common follow-up templates
        # Only do this if no main question was detected
        if self.find_question_in_speech(agent_speech) is None:
            # Check if it's a question (has question mark or question words)
            question_words = ['what', 'why', 'how', 'when', 'where', 'who', 'which', 'could', 'can', 'would']
            # Only apply English question_words heuristic for English
            apply_qwords = False
            lang = self._lang_hint or 'unknown'
            if not lang and self._lang_detector:
                try:
                    lang = self._lang_detector(agent_speech) or 'unknown'
                except Exception:
                    lang = 'unknown'
            if lang in self.apply_bonuses_langs or (lang == 'unknown' and 'en' in self.apply_bonuses_langs):
                apply_qwords = True
            is_question = '?' in agent_speech or (apply_qwords and any(agent_lower.startswith(word) for word in question_words))
            
            # If it's a short question without matching a main question, likely a follow-up
            if is_question and word_count < 12:
                logger.debug("Detected short follow-up question (semantic)")
                return True
        
        return False
    
    def get_similarity_scores(self, agent_speech: str) -> List[Tuple[int, float]]:
        """
        Get similarity scores for all questions (useful for debugging).
        
        Returns:
            List of (question_number, score) tuples sorted by score
        """
        if not agent_speech or not agent_speech.strip():
            return []
        
        agent_embedding = self._get_embedding(agent_speech)
        similarities = util.pytorch_cos_sim(agent_embedding, self.question_embeddings)[0]
        
        scores = []
        for idx, score in enumerate(similarities, 1):
            score_value = score.item()
            scores.append((idx, score_value))
        
        return sorted(scores, key=lambda x: x[1], reverse=True)
