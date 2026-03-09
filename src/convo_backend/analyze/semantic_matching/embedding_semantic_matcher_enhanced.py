"""
Enhanced semantic matching with cross-language support and BM25 hybrid retrieval.

Handles two distinct scenarios:
  Same-language  : hybrid scoring (BM25 + dense vector) for maximum accuracy
  Cross-language : dense vector only (BM25 is skipped — tokens differ across languages)

Threshold profiles
------------------
Cross-language local         : sim=0.40, gap=0.00
Same-language English        : sim=0.65, gap=0.07
Same-language non-English    : sim=0.46, gap=0.05
"""

from __future__ import annotations

import asyncio
import re
import logging
import os
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from sentence_transformers import SentenceTransformer, util
import threading

from convo_backend.analyze.semantic_matching._bm25 import BM25Index

logger = logging.getLogger("embedding-semantic-matcher-enhanced")

# ---------------------------------------------------------------------------
# Shared model cache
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
    name = model_name or os.getenv("QUESTION_MATCHER_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")
    return _get_or_load_model(name)


# ---------------------------------------------------------------------------
# Enhanced matcher
# ---------------------------------------------------------------------------

class EmbeddingSemanticQuestionMatcher:
    """
    Cross-language-aware question matcher with BM25 hybrid scoring.

    For same-language sessions (the common case) it combines dense
    cosine similarity with BM25 sparse retrieval for better precision
    and recall. For cross-language sessions it falls back to pure vector
    similarity (BM25 cannot match across languages).
    """

    def __init__(
        self,
        questions: List[Dict],
        similarity_threshold: float = 0.65,
        language_code: Optional[str] = None,
        questions_language_code: Optional[str] = None,
    ):
        self.questions = questions
        self.question_texts = [q.get("question", "") for q in questions]

        self._participant_lang = (language_code or "en").strip().lower()
        self._questions_lang = (questions_language_code or self._participant_lang).strip().lower()
        self._is_cross_language = self._participant_lang != self._questions_lang

        if self._is_cross_language:
            logger.info(
                f"[Enhanced] Cross-language: questions='{self._questions_lang}', "
                f"participant='{self._participant_lang}'"
            )

        self._configure_thresholds(similarity_threshold)

        # Hybrid alpha — 0 for cross-language (BM25 disabled), 0.75 for same-lang
        self._hybrid_alpha: float = (
            1.0  # pure vector for cross-language
            if self._is_cross_language
            else float(os.getenv("QUESTION_MATCHER_HYBRID_ALPHA", "0.75"))
        )

        # Dense model
        model_name = os.getenv("QUESTION_MATCHER_MODEL", "paraphrase-multilingual-MiniLM-L12-v2")
        self.model = _get_or_load_model(model_name)

        self.question_embeddings: torch.Tensor = self.model.encode(
            self.question_texts,
            convert_to_tensor=True,
            show_progress_bar=False,
        )

        # BM25 sparse index — only useful for same-language
        self._bm25 = BM25Index(self.question_texts) if not self._is_cross_language else None

        # Inter-question confusion matrix for adaptive gap (same-language only)
        self._confusion_matrix: Optional[np.ndarray] = None
        if not self._is_cross_language:
            sims = util.pytorch_cos_sim(self.question_embeddings, self.question_embeddings).cpu().numpy()
            np.fill_diagonal(sims, 0.0)
            self._confusion_matrix = sims

        # Embedding cache
        self._embedding_cache: Dict[str, torch.Tensor] = {}
        self._cache_size_limit = 100
        # Tracks dynamic question indices already registered via add_dynamic_question
        self._dynamic_registered: set = set()

        logger.info(
            f"[Enhanced] Ready: {len(questions)} questions, "
            f"cross_lang={self._is_cross_language}, "
            f"threshold={self.similarity_threshold:.2f}, "
            f"hybrid_alpha={self._hybrid_alpha:.2f}"
        )

    # ------------------------------------------------------------------
    # Threshold configuration
    # ------------------------------------------------------------------

    def _configure_thresholds(self, base: float) -> None:
        def _f(key: str, default: float) -> float:
            try:
                return float(os.getenv(key, default))
            except Exception:
                return default

        if self._is_cross_language:
            self.similarity_threshold = _f("CROSS_LANG_THRESHOLD", 0.40)
            self.gap_delta = _f("CROSS_LANG_GAP_DELTA", 0.00)
        elif self._participant_lang == "en":
            self.similarity_threshold = _f("QUESTION_MATCHER_THRESHOLD", base)
            self.gap_delta = _f("QUESTION_MATCHER_GAP_DELTA", 0.07)
        else:
            self.similarity_threshold = _f("QUESTION_MATCHER_THRESHOLD_NON_EN", 0.46)
            self.gap_delta = _f("QUESTION_MATCHER_GAP_DELTA_NON_EN", 0.05)

        self._apply_structural_bonuses = (
            not self._is_cross_language and self._participant_lang == "en"
        )

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def find_question_in_speech(
        self,
        agent_speech: str,
        exclude_indices: Optional[set] = None,
    ) -> Optional[int]:
        if not agent_speech or not agent_speech.strip():
            return None

        explicit = self._check_explicit_marker(agent_speech)
        if explicit:
            if exclude_indices and explicit in exclude_indices:
                logger.debug(f"[Enhanced] Explicit marker Q{explicit} excluded")
            else:
                logger.info(f"[Enhanced] Explicit marker -> Q{explicit}")
                return explicit

        hybrid = self._compute_hybrid_scores(agent_speech)
        if self._apply_structural_bonuses:
            hybrid = [(q, s + self._structural_bonus(agent_speech, self.question_texts[q - 1])) for q, s in hybrid]

        if exclude_indices:
            hybrid = [(q, s) for q, s in hybrid if q not in exclude_indices]

        top_two = sorted(hybrid, key=lambda x: x[1], reverse=True)[:2]
        if not top_two:
            return None

        best_q, best_score = top_two[0]
        gap_ok = True
        if len(top_two) == 2:
            gap = top_two[0][1] - top_two[1][1]
            required = self._adaptive_gap(best_q, top_two)
            gap_ok = gap >= required
            if not gap_ok:
                logger.debug(f"[Enhanced] Gap {gap:.3f} < required {required:.3f}")

        if best_score >= self.similarity_threshold and gap_ok:
            logger.info(f"[Enhanced] Match Q{best_q} score={best_score:.3f} cross_lang={self._is_cross_language}")
            return best_q

        logger.debug(f"[Enhanced] No match. Best={best_score:.3f} thr={self.similarity_threshold:.3f} gap_ok={gap_ok}")
        return None

    async def find_question_in_speech_async(
        self,
        agent_speech: str,
        exclude_indices: Optional[set] = None,
    ) -> Optional[int]:
        """Async wrapper so agent.py can use a uniform async API for both matcher types."""
        return await asyncio.to_thread(self.find_question_in_speech, agent_speech, exclude_indices)

    async def detect_answered_questions(
        self,
        user_speech: str,
        exclude_indices: set,
        threshold: float = 0.55,
    ) -> set:
        """
        Smart Skip: detect which future questions the user already answered.

        Splits the utterance into clause-level chunks and scores each chunk
        independently, then takes the max score per question.  This prevents
        multi-topic utterances from diluting the embedding of a specific topic
        that directly answers a future question (e.g. "I love the layout and
        purple is my favourite colour" would score poorly as a whole against
        "What are your favourite colours?" but the clause "purple is my
        favourite colour" scores well above threshold).

        Returns a set of 1-indexed question numbers where at least one chunk
        scored >= threshold.
        """
        if not user_speech or not user_speech.strip():
            return set()

        # Split on sentence boundaries and common clause connectors.
        # Keep chunks >= 4 words so one-word fillers ("yeah", "so") are ignored.
        raw_chunks = re.split(r'[.!?;]|\s+(?:and|but|because|so|since|although|though|while|when)\s+', user_speech)
        chunks = [c.strip() for c in raw_chunks if len(c.strip().split()) >= 4]
        if not chunks:
            chunks = [user_speech]

        best_scores: dict = {}
        for chunk in chunks:
            # Use vector-only scores for smart skip: BM25 penalises user answers that don't
            # share vocabulary with the question (e.g. user says "purple is my fav colour"
            # vs Q "which app colours do you like?" — "app" missing from answer tanks BM25).
            for q, score in self._compute_vector_scores(chunk):
                if score > best_scores.get(q, 0.0):
                    best_scores[q] = score

        # Log all candidate scores above a low floor so threshold tuning is visible in logs.
        candidates = {q: s for q, s in best_scores.items() if q not in exclude_indices and s >= 0.35}
        if candidates:
            top = sorted(candidates.items(), key=lambda x: -x[1])
            logger.debug(f"[Enhanced/SmartSkip] Candidate scores (threshold={threshold}): {top}")

        matched = {q for q, score in best_scores.items() if q not in exclude_indices and score >= threshold}
        if matched:
            logger.info(f"[Enhanced/SmartSkip] Pre-answered questions: {matched} (chunk-level scoring, {len(chunks)} chunks)")
        return matched

    def add_dynamic_question(self, question_text: str, question_index: int) -> None:
        """
        Register a dynamically inserted question so the tracker can detect it.

        Called from agent.py when BranchingEngine inserts a follow-up via
        add_questions rules. Appends the question text and its embedding so
        find_question_in_speech returns the correct 1-indexed question_index.

        question_index must equal len(self.question_texts) + 1 (i.e. appended
        in insertion order) — BranchingEngine assigns indices sequentially so
        this invariant holds when called from _on_branch_update.
        """
        if question_index in self._dynamic_registered:
            return  # Already registered — idempotent
        expected_next = len(self.question_texts) + 1
        if question_index != expected_next:
            logger.warning(
                f"[Enhanced] add_dynamic_question: expected index {expected_next}, "
                f"got {question_index} — skipping to avoid index misalignment"
            )
            return
        self._dynamic_registered.add(question_index)
        self.questions.append({"question": question_text})
        self.question_texts.append(question_text)
        new_emb = self.model.encode(
            [question_text], convert_to_tensor=True, show_progress_bar=False
        )
        self.question_embeddings = torch.cat([self.question_embeddings, new_emb], dim=0)
        if self._bm25 is not None:
            self._bm25 = BM25Index(self.question_texts)
        # Confusion matrix dimensions are now stale — rebuild to keep adaptive gap correct
        if self._confusion_matrix is not None:
            sims = util.pytorch_cos_sim(
                self.question_embeddings, self.question_embeddings
            ).cpu().numpy()
            np.fill_diagonal(sims, 0.0)
            self._confusion_matrix = sims
        logger.info(f"[Enhanced] Registered dynamic Q{question_index}: {question_text[:60]}")

    def is_follow_up_question(self, agent_speech: str) -> bool:
        if not agent_speech or len(agent_speech.strip()) < 10:
            return False

        speech_lower = agent_speech.lower().strip()

        # Universal follow-up patterns
        _PATTERNS = [
            r"tell me more", r"could you (?:elaborate|explain|describe|expand)",
            r"can you (?:elaborate|explain|give|walk)",
            r"what do you mean", r"when you (?:say|said|mentioned)",
            r"(?:just )?to (?:clarify|confirm|understand)",
            r"for (?:example|instance)", r"such as",
            r"^(?:oh|ah|hmm|okay|alright|right|i see|got it|interesting)",
            r"thanks? for (?:sharing|that|explaining)",
            r"why (?:is that|do you|did you)",
            r"can you walk me through",
            r"what specifically",
            r"konnen sie mehr",     # German
            r"pourquoi pensez-vous",  # French
            r"puedes contarme mas",   # Spanish
        ]
        for pat in _PATTERNS:
            if re.search(pat, speech_lower):
                return True

        if len(speech_lower.split()) <= 5:
            return True

        # Semantic fallback: compare against multilingual follow-up templates
        templates = [
            "Can you tell me more about that?",
            "Could you elaborate on that?",
            "Why do you think that?",
            "Können Sie mehr dazu sagen?",
            "Pourquoi pensez-vous cela?",
            "¿Puedes contarme más?",
        ]
        speech_emb = self._get_embedding(agent_speech)
        tmpl_emb = self.model.encode(templates, convert_to_tensor=True, show_progress_bar=False)
        max_sim = float(util.pytorch_cos_sim(speech_emb, tmpl_emb).max())
        threshold = 0.55 if self._is_cross_language else 0.65
        return max_sim > threshold

    def get_debug_info(self, agent_speech: str) -> Dict:
        if not agent_speech or not agent_speech.strip():
            return {"error": "Empty speech"}

        hybrid = self._compute_hybrid_scores(agent_speech)
        vec_scores_dict = dict(self._compute_vector_scores(agent_speech))
        bm25_scores_dict: Dict[int, float] = {}
        if self._bm25 is not None:
            raw = self._bm25.score(agent_speech)
            bm25_scores_dict = {i + 1: float(raw[i]) for i in range(len(raw))}

        result = {
            "participant_language": self._participant_lang,
            "questions_language": self._questions_lang,
            "is_cross_language": self._is_cross_language,
            "threshold": self.similarity_threshold,
            "gap_delta": self.gap_delta,
            "hybrid_alpha": self._hybrid_alpha,
            "speech": agent_speech[:100],
            "similarities": [],
        }

        hybrid_dict = dict(hybrid)
        for q_num in range(1, len(self.question_texts) + 1):
            bonus = (
                self._structural_bonus(agent_speech, self.question_texts[q_num - 1])
                if self._apply_structural_bonuses else 0.0
            )
            result["similarities"].append({
                "question_num": q_num,
                "question_text": self.question_texts[q_num - 1][:60],
                "vector_score": round(vec_scores_dict.get(q_num, 0.0), 4),
                "bm25_score": round(bm25_scores_dict.get(q_num, 0.0), 4),
                "hybrid_score": round(hybrid_dict.get(q_num, 0.0), 4),
                "bonus": round(bonus, 4),
                "total": round(hybrid_dict.get(q_num, 0.0) + bonus, 4),
                "above_threshold": (hybrid_dict.get(q_num, 0.0) + bonus) >= self.similarity_threshold,
            })

        result["similarities"].sort(key=lambda x: x["total"], reverse=True)
        top = result["similarities"][0]["total"] if result["similarities"] else 0.0
        result["recommendation"] = (
            f"Match: Q{result['similarities'][0]['question_num']}"
            if top >= self.similarity_threshold
            else f"No match. Best={top:.3f} < thr={self.similarity_threshold:.3f}"
        )
        return result

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _compute_vector_scores(self, query: str) -> List[Tuple[int, float]]:
        emb = self._get_embedding(query)
        sims = util.pytorch_cos_sim(emb, self.question_embeddings)[0].cpu().numpy()
        return [(i + 1, float(sims[i])) for i in range(len(sims))]

    def _compute_hybrid_scores(self, query: str) -> List[Tuple[int, float]]:
        vec = np.array([s for _, s in sorted(self._compute_vector_scores(query))])
        if self._bm25 is not None and self._hybrid_alpha < 1.0:
            bm25 = self._bm25.score(query)
            hybrid = self._hybrid_alpha * vec + (1.0 - self._hybrid_alpha) * bm25
        else:
            hybrid = vec
        return [(i + 1, float(hybrid[i])) for i in range(len(hybrid))]

    def _adaptive_gap(self, best_q: int, top_two: List[Tuple[int, float]]) -> float:
        base = self.gap_delta
        if self._confusion_matrix is None or len(top_two) < 2:
            return base
        i, j = best_q - 1, top_two[1][0] - 1
        if 0 <= i < len(self._confusion_matrix) and 0 <= j < len(self._confusion_matrix):
            inter = float(self._confusion_matrix[i][j])
            if inter >= 0.70:
                return base + 0.08
            elif inter >= 0.55:
                return base + 0.04
        return base

    def _get_embedding(self, text: str) -> torch.Tensor:
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        emb = self.model.encode(text, convert_to_tensor=True, show_progress_bar=False)
        if len(self._embedding_cache) >= self._cache_size_limit:
            self._embedding_cache.pop(next(iter(self._embedding_cache)))
        self._embedding_cache[text] = emb
        return emb

    def _check_explicit_marker(self, speech: str) -> Optional[int]:
        sl = speech.lower()
        for pattern in [
            r"question (?:number )?(\d+)",
            r"(\d+)(?:st|nd|rd|th) question",
            r"q(\d+)",
            r"frage (\d+)",       # German
            r"pregunta (\d+)",    # Spanish
            r"vraag (\d+)",       # Dutch
        ]:
            m = re.search(pattern, sl)
            if m:
                q = int(m.group(1))
                if 1 <= q <= len(self.questions):
                    return q
        return None

    def _structural_bonus(self, speech: str, question: str) -> float:
        """Small keyword-overlap bonus — English same-language only."""
        al, ql = speech.lower(), question.lower()
        if "one word" in ql and re.search(r"\b(?:one|single) word\b", al):
            return 0.12
        bonus = 0.0
        if "compare" in ql and re.search(r"\b(?:compare|comparison|versus|vs)\b", al):
            bonus += 0.08
        if ("suggest" in ql or "improve" in ql) and re.search(r"\b(?:suggest|improve|recommend)\b", al):
            bonus += 0.08
        if ("scale" in ql or "rate" in ql) and re.search(r"\b(?:scale|rate|rating)\b", al):
            bonus += 0.07
        return min(bonus, 0.16)
