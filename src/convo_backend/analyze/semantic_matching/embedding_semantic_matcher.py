"""
Advanced semantic matching using sentence embeddings + BM25 hybrid retrieval.

Combines dense vector similarity (sentence-transformers) with sparse BM25
keyword matching for higher accuracy and fewer false positives/negatives.
The hybrid approach catches cases where:
  - Pure vector misses exact keyword matches (BM25 fills the gap)
  - Pure BM25 misses paraphrased questions (vector fills the gap)

Hybrid scoring: final_score = alpha * vector_score + (1 - alpha) * bm25_score
Default alpha = 0.75 (env: QUESTION_MATCHER_HYBRID_ALPHA)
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

# ---------------------------------------------------------------------------
# Model cache — loaded once per process
# ---------------------------------------------------------------------------

_MODEL_CACHE: Dict[str, SentenceTransformer] = {}
_MODEL_LOCK = threading.Lock()


def _get_or_load_model(model_name: str) -> SentenceTransformer:
    with _MODEL_LOCK:
        if model_name in _MODEL_CACHE:
            return _MODEL_CACHE[model_name]
        model = SentenceTransformer(model_name)
        _MODEL_CACHE[model_name] = model
        return model


def preload_model(model_name: Optional[str] = None) -> SentenceTransformer:
    """Preload the model into process cache (sync). Safe to call multiple times."""
    name = model_name or os.getenv("QUESTION_MATCHER_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")
    return _get_or_load_model(name)


# Shared BM25 implementation (no extra packages)
from convo_backend.analyze.semantic_matching._bm25 import BM25Index as _BM25Index


# ---------------------------------------------------------------------------
# Question cluster analysis — identify "confused pairs"
# ---------------------------------------------------------------------------

def _build_confusion_matrix(embeddings: torch.Tensor) -> np.ndarray:
    """
    Pre-compute pairwise cosine similarities between questions.
    Used to detect questions that are semantically close (confusion risk).
    Returns an (N x N) numpy array.
    """
    sims = util.pytorch_cos_sim(embeddings, embeddings).cpu().numpy()
    np.fill_diagonal(sims, 0.0)  # ignore self-similarity
    return sims


# ---------------------------------------------------------------------------
# Main matcher class
# ---------------------------------------------------------------------------

class EmbeddingSemanticQuestionMatcher:
    """
    Hybrid (dense + sparse) question matcher with adaptive thresholds.

    Dense component  : sentence-transformers cosine similarity
    Sparse component : BM25 keyword retrieval
    Fusion           : weighted sum via QUESTION_MATCHER_HYBRID_ALPHA (default 0.75)

    Improvements over the pure-vector baseline
    ------------------------------------------
    1. BM25 catches literal keyword matches the vector model may miss.
    2. Pre-computed question confusion matrix raises the gap requirement for
       question pairs that are inherently similar, preventing false positives.
    3. Per-pair adaptive gap thresholds (based on inter-question similarity).
    4. Async-compatible batch detect for Smart Skip.
    """

    def __init__(
        self,
        questions: List[Dict],
        similarity_threshold: float = 0.65,
        language_code: Optional[str] = None,
    ):
        self.questions = questions
        self.question_texts = [q.get("question", "") for q in questions]

        # --- Thresholds (env overrides) ---
        def _env_float(key: str, default: float) -> float:
            try:
                return float(os.getenv(key, default))
            except Exception:
                return default

        self.similarity_threshold = _env_float("QUESTION_MATCHER_THRESHOLD", similarity_threshold)
        self.non_en_threshold     = _env_float("QUESTION_MATCHER_THRESHOLD_NON_EN", 0.56)
        self.gap_delta            = _env_float("QUESTION_MATCHER_GAP_DELTA", 0.07)
        self.non_en_gap_delta     = _env_float("QUESTION_MATCHER_GAP_DELTA_NON_EN", 0.02)
        self.hybrid_alpha         = _env_float("QUESTION_MATCHER_HYBRID_ALPHA", 0.75)

        self.apply_bonuses_langs: set = {
            lang.strip().lower()
            for lang in os.getenv("QUESTION_MATCHER_APPLY_EN_BONUSES_LANGS", "en").split(",")
            if lang.strip()
        }

        # --- Load model (shared cache) ---
        model_name = os.getenv("QUESTION_MATCHER_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")
        logger.info(f"[Matcher] Loading model: {model_name}")
        self.model = _get_or_load_model(model_name)

        # --- Pre-compute dense embeddings ---
        logger.info(f"[Matcher] Encoding {len(self.question_texts)} questions…")
        self.question_embeddings: torch.Tensor = self.model.encode(
            self.question_texts,
            convert_to_tensor=True,
            show_progress_bar=False,
        )

        # --- BM25 index ---
        self._bm25 = _BM25Index(self.question_texts)
        logger.info("[Matcher] BM25 index built")

        # --- Confusion matrix: pairwise inter-question similarities ---
        # Entries > 0.6 indicate pairs that look similar → need larger gap
        self._confusion_matrix = _build_confusion_matrix(self.question_embeddings)

        # --- Embedding cache for agent speech ---
        self._embedding_cache: Dict[str, torch.Tensor] = {}
        self._cache_size_limit = 100

        # --- Language hint ---
        self._lang_hint = (language_code or "").strip().lower() or None
        self._lang_detector = None
        try:
            from langdetect import detect  # type: ignore
            self._lang_detector = detect
            logger.info("[Matcher] Language detection enabled (langdetect)")
        except Exception:
            logger.info("[Matcher] langdetect not available")

        logger.info(f"[Matcher] Ready: {len(questions)} questions, hybrid_alpha={self.hybrid_alpha}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """
        Detect which primary question the agent is asking.

        Returns question number (1-indexed) or None if no confident match.
        """
        if not agent_speech or not agent_speech.strip():
            return None

        agent_lower = agent_speech.lower()
        lang = self._detect_language(agent_speech)

        # Fast path: explicit numeric markers (language-aware)
        if lang in self.apply_bonuses_langs or (lang == "unknown" and "en" in self.apply_bonuses_langs):
            for pattern, extractor in [
                (r"question (?:number )?(\d+)", lambda m: int(m.group(1))),
                (r"(\d+)(?:st|nd|rd|th) question", lambda m: int(m.group(1))),
            ]:
                match = re.search(pattern, agent_lower)
                if match:
                    q_num = extractor(match)
                    if 1 <= q_num <= len(self.questions):
                        logger.info(f"[Matcher] Explicit marker → Q{q_num} (lang={lang})")
                        return q_num

        # Hybrid scoring
        hybrid_scores = self._compute_hybrid_scores(agent_speech, lang)
        adjusted = self._apply_structural_bonuses(agent_speech, hybrid_scores, lang)

        # Sort and pick top two for gap analysis
        top_two = sorted(adjusted, key=lambda x: x[1], reverse=True)[:2]
        if not top_two:
            return None

        best_q, best_score = top_two[0]

        # Adaptive gap threshold based on question confusion
        gap_required = self._adaptive_gap(best_q, top_two, lang)
        gap_ok = True
        if len(top_two) == 2:
            gap = top_two[0][1] - top_two[1][1]
            gap_ok = gap >= gap_required

        lang_threshold = (
            self.similarity_threshold
            if (lang in self.apply_bonuses_langs or lang == "en")
            else self.non_en_threshold
        )

        if best_score >= lang_threshold and gap_ok:
            logger.info(
                f"[Matcher] Match → Q{best_q} (hybrid={best_score:.3f}, "
                f"lang={lang}, gap_ok={gap_ok})"
            )
            return best_q

        logger.debug(
            f"[Matcher] No match. Best Q{best_q}={best_score:.3f} "
            f"(thr={lang_threshold:.3f}, gap_ok={gap_ok})"
        )
        return None

    async def detect_answered_questions(
        self,
        user_speech: str,
        exclude_indices: set,
        threshold: float = 0.55,
    ) -> set:
        """
        Detect which (not-yet-asked) questions the participant may have
        already answered in their response (Smart Skip).

        Splits the utterance into clause-level chunks and scores each chunk
        independently, then takes the max score per question.  This prevents
        multi-topic utterances from diluting the embedding of a specific topic
        that directly answers a future question.

        Returns a set of 1-indexed question numbers.
        """
        if not user_speech or not user_speech.strip():
            return set()

        # Split on sentence boundaries and common clause connectors.
        # Keep chunks >= 4 words so one-word fillers are ignored.
        raw_chunks = re.split(r'[.!?;]|\s+(?:and|but|because|so|since|although|though|while|when)\s+', user_speech)
        chunks = [c.strip() for c in raw_chunks if len(c.strip().split()) >= 4]
        if not chunks:
            chunks = [user_speech]

        best_scores: dict = {}
        for chunk in chunks:
            for q_num, score in self._compute_hybrid_scores(chunk, "unknown"):
                if score > best_scores.get(q_num, 0.0):
                    best_scores[q_num] = score

        matched = {q for q, score in best_scores.items() if q not in exclude_indices and score >= threshold}
        if matched:
            logger.info(f"[SmartSkip] Participant implicitly answered: {matched} (chunk-level scoring, {len(chunks)} chunks)")
        return matched

    def is_follow_up_question(self, agent_speech: str) -> bool:
        """
        Determine if the agent speech is a follow-up probe rather than a
        primary question.
        """
        if not agent_speech or not agent_speech.strip():
            return False

        agent_lower = agent_speech.lower()
        word_count = len(agent_lower.split())

        # Pattern-based — highest precision
        _FOLLOW_UP_PATTERNS = [
            r"tell me more",
            r"could you (?:elaborate|explain|describe|expand|clarify)",
            r"can you (?:elaborate|explain|describe|expand|clarify|give)",
            r"more (?:details|about|on that|specifically)",
            r"go into more detail",
            r"what do you mean",
            r"when you (?:say|said|mentioned)",
            r"you (?:mentioned|said|stated)",
            r"(?:just )?to (?:clarify|confirm|understand)",
            r"for (?:example|instance)",
            r"such as",
            r"like what",
            r"can you give (?:me |us )?(?:an example|examples|a concrete)",
            r"^(?:oh|ah|hmm|okay|alright|right|i see|got it|understood|interesting|fascinating|cool|great|good to know)",
            r"thanks? for (?:sharing|that|explaining|clarifying)",
            r"appreciate (?:that|you|your)",
            r"(?:anything|something) else",
            r"what else",
            r"besides that|other than that",
            r"(?:and|but) what about|how about",
            r"no (?:worries|problem|rush)",
            r"take your time",
            r"that(?:'s)? (?:fine|okay|alright|interesting)",
            r"why (?:is that|do you|did you|so)",
            r"can you walk me through",
            r"what specifically",
            r"could you be more specific",
        ]
        for pattern in _FOLLOW_UP_PATTERNS:
            if re.search(pattern, agent_lower):
                return True

        # Very short utterances are almost always follow-ups or acks
        if word_count <= 5:
            return True

        # If it matches no primary question and has question markers → follow-up
        if self.find_question_in_speech(agent_speech) is None:
            lang = self._detect_language(agent_speech)
            apply_q_words = lang in self.apply_bonuses_langs or (
                lang == "unknown" and "en" in self.apply_bonuses_langs
            )
            q_words = ["what", "why", "how", "when", "where", "who", "which", "could", "can", "would"]
            is_question = "?" in agent_speech or (
                apply_q_words and any(agent_lower.startswith(w) for w in q_words)
            )
            if is_question and word_count < 14:
                return True

        return False

    def get_similarity_scores(self, agent_speech: str) -> List[Tuple[int, float]]:
        """Return hybrid scores for all questions sorted descending (debug)."""
        if not agent_speech or not agent_speech.strip():
            return []
        lang = self._detect_language(agent_speech)
        return sorted(
            self._compute_hybrid_scores(agent_speech, lang),
            key=lambda x: x[1],
            reverse=True,
        )

    def get_similarity_scores_for_indices(
        self, agent_speech: str, indices: List[int]
    ) -> List[Tuple[int, float]]:
        """Compute hybrid scores only for a subset of question indices (1-indexed)."""
        if not agent_speech or not agent_speech.strip() or not indices:
            return []
        valid = sorted({i for i in indices if 1 <= i <= len(self.question_texts)})
        lang = self._detect_language(agent_speech)
        all_scores = dict(self._compute_hybrid_scores(agent_speech, lang))
        return sorted(
            [(q, all_scores[q]) for q in valid if q in all_scores],
            key=lambda x: x[1],
            reverse=True,
        )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _detect_language(self, text: str) -> str:
        if self._lang_hint:
            return self._lang_hint
        if self._lang_detector:
            try:
                return self._lang_detector(text) or "unknown"
            except Exception:
                pass
        return "unknown"

    def _get_embedding(self, text: str) -> torch.Tensor:
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        emb = self.model.encode(text, convert_to_tensor=True, show_progress_bar=False)
        if len(self._embedding_cache) >= self._cache_size_limit:
            self._embedding_cache.pop(next(iter(self._embedding_cache)))
        self._embedding_cache[text] = emb
        return emb

    def _compute_hybrid_scores(
        self, query: str, lang: str
    ) -> List[Tuple[int, float]]:
        """
        Compute hybrid scores for all questions.

        Returns list of (1-indexed question number, hybrid_score).
        """
        # Dense
        q_emb = self._get_embedding(query)
        vec_scores = util.pytorch_cos_sim(q_emb, self.question_embeddings)[0].cpu().numpy()

        # Sparse BM25
        bm25_scores = self._bm25.score(query)  # normalised [0, 1]

        # Weighted fusion
        alpha = self.hybrid_alpha
        hybrid = alpha * vec_scores + (1.0 - alpha) * bm25_scores

        return [(idx + 1, float(hybrid[idx])) for idx in range(len(hybrid))]

    def _apply_structural_bonuses(
        self,
        agent_speech: str,
        scores: List[Tuple[int, float]],
        lang: str,
    ) -> List[Tuple[int, float]]:
        """Add small structural bonuses for English-like languages."""
        if lang not in self.apply_bonuses_langs and not (
            lang == "unknown" and "en" in self.apply_bonuses_langs
        ):
            return scores

        result = []
        for q_num, score in scores:
            q_text = self.question_texts[q_num - 1]
            bonus = self._calculate_structural_bonus(agent_speech, q_text)
            result.append((q_num, score + bonus))
        return result

    def _adaptive_gap(
        self,
        best_q: int,
        top_two: List[Tuple[int, float]],
        lang: str,
    ) -> float:
        """
        Return the minimum required gap between top-1 and top-2 scores.

        If the top-2 questions are inherently similar (confusion matrix ≥ 0.6),
        require a larger gap to avoid false positives.
        """
        base_gap = (
            self.gap_delta
            if (lang in self.apply_bonuses_langs or lang == "en")
            else self.non_en_gap_delta
        )

        if len(top_two) < 2:
            return base_gap

        second_q = top_two[1][0]
        # confusion_matrix is 0-indexed; questions are 1-indexed
        i, j = best_q - 1, second_q - 1
        if 0 <= i < len(self._confusion_matrix) and 0 <= j < len(self._confusion_matrix[i]):
            inter_sim = float(self._confusion_matrix[i][j])
            if inter_sim >= 0.70:
                return base_gap + 0.08   # high confusion → raise bar
            elif inter_sim >= 0.55:
                return base_gap + 0.04   # moderate confusion → small raise

        return base_gap

    def _calculate_structural_bonus(self, agent_speech: str, question: str) -> float:
        """
        Small keyword-overlap bonus for English structural patterns.
        Kept intentionally light so BM25 does most of the sparse work.
        """
        agent_lower = agent_speech.lower()
        question_lower = question.lower()
        bonus = 0.0

        # "One word" marker is very distinctive
        if "one word" in question_lower and (
            "one word" in agent_lower or "single word" in agent_lower
        ):
            return 0.12  # early return — no need to check further

        if "compare" in question_lower and re.search(
            r"\b(?:compare|comparison|versus|vs)\b", agent_lower
        ):
            bonus += 0.08

        if ("suggest" in question_lower or "improve" in question_lower) and re.search(
            r"\b(?:suggest|improve|recommend|add|remove)\b", agent_lower
        ):
            bonus += 0.08

        if ("scale" in question_lower or "rate" in question_lower or "rating" in question_lower) and re.search(
            r"\b(?:scale|rate|rating|score)\b", agent_lower
        ):
            bonus += 0.08

        frequency_words = {"daily", "weekly", "monthly", "occasionally", "often", "frequently"}
        if any(w in question_lower for w in frequency_words) and any(
            w in agent_lower for w in frequency_words
        ):
            bonus += 0.07

        return min(bonus, 0.18)  # cap total structural bonus
