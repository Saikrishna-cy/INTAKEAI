"""
Universal semantic matcher — provider-agnostic with BM25 hybrid retrieval.

Works with any embedding provider (local sentence-transformers, OpenAI,
or the hybrid circuit-breaker provider). Backward-compatible with the
original EmbeddingSemanticQuestionMatcher.

Scoring strategy
----------------
Same-language : hybrid = alpha * vector + (1-alpha) * BM25  (default alpha=0.75)
Cross-language: pure vector only (BM25 tokens don't translate)

Threshold profiles (per provider + language)
--------------------------------------------
OpenAI cross-lang    : sim=0.40, gap=0.05
OpenAI English       : sim=0.50, gap=0.08
OpenAI non-English   : sim=0.46, gap=0.05
Local cross-lang     : sim=0.40, gap=0.00
Local English        : sim=0.65, gap=0.07
Local non-English    : sim=0.46, gap=0.05
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
from sentence_transformers import util

from convo_backend.embeddings.config import EmbeddingConfig
from convo_backend.embeddings.factory import EmbeddingProviderFactory
from convo_backend.embeddings.providers.base import EmbeddingProvider
from convo_backend.analyze.semantic_matching._bm25 import BM25Index

logger = logging.getLogger("universal-semantic-matcher")


class UniversalSemanticQuestionMatcher:
    """
    Provider-agnostic question matcher with BM25 hybrid scoring.

    Usage (async initialisation required before first match):
        matcher = UniversalSemanticQuestionMatcher(questions, language_code="en")
        await matcher.initialize()
        q_num = matcher.find_question_in_speech(speech)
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
        self.questions = questions
        self.question_texts = [q.get("question", "") for q in questions]

        self._participant_lang = (language_code or "en").strip().lower()
        self._questions_lang = (questions_language_code or self._participant_lang).strip().lower()
        self._is_cross_language = self._participant_lang != self._questions_lang

        if self._is_cross_language:
            logger.info(
                f"[Universal] Cross-language: questions='{self._questions_lang}', "
                f"participant='{self._participant_lang}'"
            )

        self._configure_thresholds(similarity_threshold)

        # Provider setup
        if provider is None:
            config = EmbeddingConfig.from_env()
            self.provider = EmbeddingProviderFactory.create_provider(config)
            self._owns_provider = True
        else:
            self.provider = provider
            self._owns_provider = False

        # BM25 (same-language only — tokens don't translate)
        self._bm25 = BM25Index(self.question_texts) if not self._is_cross_language else None

        # Hybrid alpha
        self._hybrid_alpha: float = (
            1.0
            if self._is_cross_language
            else float(os.getenv("QUESTION_MATCHER_HYBRID_ALPHA", "0.75"))
        )

        # Embeddings (populated in initialize())
        self.question_embeddings: Optional[torch.Tensor] = None
        self._initialized = False
        self._precomputed_embeddings = precomputed_embeddings

        # Confusion matrix (set after initialize())
        self._confusion_matrix: Optional[np.ndarray] = None

        # Embedding cache
        self._embedding_cache: Dict[str, np.ndarray] = {}
        self._cache_size_limit = 100
        # Tracks dynamic question indices already registered via add_dynamic_question
        self._dynamic_registered: set = set()

        logger.info(
            f"[Universal] Provider={self.provider.get_provider_name()}, "
            f"cross_lang={self._is_cross_language}, threshold={self.similarity_threshold:.2f}"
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

        provider_type = os.getenv("EMBEDDING_PROVIDER", "local")

        if provider_type in ("openai", "hybrid"):
            if self._is_cross_language:
                self.similarity_threshold = _f("OPENAI_CROSS_LANG_THRESHOLD", 0.40)
                self.gap_delta = _f("OPENAI_CROSS_LANG_GAP_DELTA", 0.05)
            elif self._participant_lang == "en":
                self.similarity_threshold = _f("OPENAI_SIMILARITY_THRESHOLD", 0.50)
                self.gap_delta = _f("OPENAI_GAP_DELTA", 0.08)
            else:
                self.similarity_threshold = _f("OPENAI_SIMILARITY_THRESHOLD_NON_EN", 0.46)
                self.gap_delta = _f("OPENAI_GAP_DELTA_NON_EN", 0.05)
        elif self._is_cross_language:
            self.similarity_threshold = _f("CROSS_LANG_THRESHOLD", 0.40)
            self.gap_delta = _f("CROSS_LANG_GAP_DELTA", 0.00)
        elif self._participant_lang == "en":
            self.similarity_threshold = _f("QUESTION_MATCHER_THRESHOLD", base)
            self.gap_delta = _f("QUESTION_MATCHER_GAP_DELTA", 0.07)
        else:
            self.similarity_threshold = _f("QUESTION_MATCHER_THRESHOLD_NON_EN", 0.46)
            self.gap_delta = _f("QUESTION_MATCHER_GAP_DELTA_NON_EN", 0.05)

        # English same-language with local provider: apply structural bonuses
        self._apply_structural_bonuses = (
            not self._is_cross_language
            and self._participant_lang == "en"
            and os.getenv("EMBEDDING_PROVIDER", "local") == "local"
        )

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Initialise the provider and pre-compute question embeddings."""
        if self._initialized:
            return

        try:
            await self.provider.initialize()
        except Exception:
            pass  # Provider init is optional if precomputed embeddings are available

        if self._precomputed_embeddings and len(self._precomputed_embeddings) == len(self.questions):
            logger.info("[Universal] Using precomputed embeddings")
            self.question_embeddings = torch.tensor(np.array(self._precomputed_embeddings))
        elif self.question_texts:
            emb_list = await self.provider.embed_batch(self.question_texts)
            self.question_embeddings = torch.tensor(np.array(emb_list))
        else:
            self.question_embeddings = torch.tensor([])

        # Build confusion matrix for adaptive gap (same-language only)
        if not self._is_cross_language and self.question_embeddings.numel() > 0:
            sims = util.pytorch_cos_sim(self.question_embeddings, self.question_embeddings).cpu().numpy()
            np.fill_diagonal(sims, 0.0)
            self._confusion_matrix = sims

        self._initialized = True
        logger.info(f"[Universal] Initialized. questions={len(self.questions)}, hybrid_alpha={self._hybrid_alpha:.2f}")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def find_question_in_speech(self, agent_speech: str) -> Optional[int]:
        """Synchronous wrapper for backward compatibility."""
        try:
            asyncio.get_running_loop()
            # Already inside an async context — run in a thread to avoid deadlock
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(asyncio.run, self.find_question_in_speech_async(agent_speech)).result()
        except RuntimeError:
            return asyncio.run(self.find_question_in_speech_async(agent_speech))

    async def find_question_in_speech_async(
        self,
        agent_speech: str,
        exclude_indices: Optional[set] = None,
    ) -> Optional[int]:
        if not agent_speech or not agent_speech.strip():
            return None

        if not self._initialized:
            await self.initialize()

        explicit = self._check_explicit_marker(agent_speech)
        if explicit:
            if exclude_indices and explicit in exclude_indices:
                logger.debug(f"[Universal] Explicit marker Q{explicit} excluded")
            else:
                logger.info(f"[Universal] Explicit marker -> Q{explicit}")
                return explicit

        hybrid = await self._compute_hybrid_scores(agent_speech)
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

        if best_score >= self.similarity_threshold and gap_ok:
            logger.info(f"[Universal] Match Q{best_q} score={best_score:.3f}")
            return best_q

        logger.debug(f"[Universal] No match. Best={best_score:.3f} thr={self.similarity_threshold:.3f} gap_ok={gap_ok}")
        return None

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

        if not self._initialized:
            await self.initialize()

        # Split on sentence boundaries and common clause connectors.
        # Keep chunks >= 4 words so one-word fillers ("yeah", "so") are ignored.
        raw_chunks = re.split(r'[.!?;]|\s+(?:and|but|because|so|since|although|though|while|when)\s+', user_speech)
        chunks = [c.strip() for c in raw_chunks if len(c.strip().split()) >= 4]
        if not chunks:
            chunks = [user_speech]

        best_scores: dict = {}
        for chunk in chunks:
            for q, score in await self._compute_hybrid_scores(chunk):
                if score > best_scores.get(q, 0.0):
                    best_scores[q] = score

        matched = {q for q, score in best_scores.items() if q not in exclude_indices and score >= threshold}
        if matched:
            logger.info(f"[Universal/SmartSkip] Pre-answered questions: {matched} (chunk-level scoring, {len(chunks)} chunks)")
        return matched

    async def add_dynamic_question(self, question_text: str, question_index: int) -> None:
        """
        Register a dynamically inserted question so the tracker can detect it.

        Mirrors EmbeddingSemanticQuestionMatcher.add_dynamic_question but uses
        the async provider API.  question_index must equal
        len(self.question_texts) + 1 — BranchingEngine assigns indices
        sequentially so this invariant holds when called from _on_branch_update.
        """
        if question_index in self._dynamic_registered:
            return  # Already registered — idempotent
        expected_next = len(self.question_texts) + 1
        if question_index != expected_next:
            logger.warning(
                f"[Universal] add_dynamic_question: expected index {expected_next}, "
                f"got {question_index} — skipping to avoid index misalignment"
            )
            return
        self._dynamic_registered.add(question_index)
        if not self._initialized:
            await self.initialize()
        self.questions.append({"question": question_text})
        self.question_texts.append(question_text)
        emb = await self.provider.embed_text(question_text)
        new_tensor = torch.tensor(np.array([emb]))
        self.question_embeddings = torch.cat([self.question_embeddings, new_tensor], dim=0)
        if self._bm25 is not None:
            self._bm25 = BM25Index(self.question_texts)
        # Rebuild confusion matrix with new dimensions
        if self._confusion_matrix is not None:
            sims = util.pytorch_cos_sim(
                self.question_embeddings, self.question_embeddings
            ).cpu().numpy()
            np.fill_diagonal(sims, 0.0)
            self._confusion_matrix = sims
        logger.info(f"[Universal] Registered dynamic Q{question_index}: {question_text[:60]}")

    def is_follow_up_question(self, agent_speech: str) -> bool:
        if not agent_speech or len(agent_speech.strip()) < 10:
            return False

        sl = agent_speech.lower().strip()
        patterns = [
            "can you tell me more", "could you elaborate", "could you explain",
            "why do you think", "what makes you say", "tell me more",
            "for example", "such as", "can you walk me through",
            "pourquoi pensez-vous",   # French
            "konnen sie mehr",        # German
        ]
        if any(p in sl for p in patterns):
            return True

        if len(sl.split()) <= 5:
            return True

        return False

    def get_debug_info(self, agent_speech: str) -> Dict:
        try:
            asyncio.get_running_loop()
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor() as pool:
                return pool.submit(asyncio.run, self.get_debug_info_async(agent_speech)).result()
        except RuntimeError:
            return asyncio.run(self.get_debug_info_async(agent_speech))

    async def get_debug_info_async(self, agent_speech: str) -> Dict:
        if not agent_speech:
            return {"error": "Empty speech"}
        if not self._initialized:
            await self.initialize()

        hybrid = await self._compute_hybrid_scores(agent_speech)
        hybrid_dict = dict(hybrid)

        vec_emb = await self._get_embedding_async(agent_speech)
        vec_tensor = torch.tensor(vec_emb)
        vec_sims = util.pytorch_cos_sim(vec_tensor, self.question_embeddings)[0].cpu().numpy()

        bm25_scores: Dict[int, float] = {}
        if self._bm25 is not None:
            raw = self._bm25.score(agent_speech)
            bm25_scores = {i + 1: float(raw[i]) for i in range(len(raw))}

        info = {
            "provider": self.provider.get_provider_name(),
            "participant_language": self._participant_lang,
            "questions_language": self._questions_lang,
            "is_cross_language": self._is_cross_language,
            "threshold": self.similarity_threshold,
            "gap_delta": self.gap_delta,
            "hybrid_alpha": self._hybrid_alpha,
            "speech": agent_speech[:100],
            "similarities": [],
        }

        for q_num in range(1, len(self.question_texts) + 1):
            bonus = (
                self._structural_bonus(agent_speech, self.question_texts[q_num - 1])
                if self._apply_structural_bonuses else 0.0
            )
            total = hybrid_dict.get(q_num, 0.0) + bonus
            info["similarities"].append({
                "question_num": q_num,
                "question_text": self.question_texts[q_num - 1][:60],
                "vector_score": round(float(vec_sims[q_num - 1]), 4),
                "bm25_score": round(bm25_scores.get(q_num, 0.0), 4),
                "hybrid_score": round(hybrid_dict.get(q_num, 0.0), 4),
                "bonus": round(bonus, 4),
                "total": round(total, 4),
                "above_threshold": total >= self.similarity_threshold,
            })

        info["similarities"].sort(key=lambda x: x["total"], reverse=True)
        best = info["similarities"][0]["total"] if info["similarities"] else 0.0
        info["recommendation"] = (
            f"Match: Q{info['similarities'][0]['question_num']}"
            if best >= self.similarity_threshold
            else f"No match. Best={best:.3f} < thr={self.similarity_threshold:.3f}"
        )
        return info

    async def close(self) -> None:
        if self._owns_provider and self.provider:
            await self.provider.close()
        self._embedding_cache.clear()
        self._initialized = False

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _compute_hybrid_scores(self, query: str) -> List[Tuple[int, float]]:
        emb = await self._get_embedding_async(query)
        emb_tensor = torch.tensor(emb)
        vec = util.pytorch_cos_sim(emb_tensor, self.question_embeddings)[0].cpu().numpy()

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

    async def _get_embedding_async(self, text: str) -> np.ndarray:
        if text in self._embedding_cache:
            return self._embedding_cache[text]
        emb = await self.provider.embed_text(text)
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
            r"frage (\d+)",
            r"pregunta (\d+)",
            r"vraag (\d+)",
        ]:
            m = re.search(pattern, sl)
            if m:
                q = int(m.group(1))
                if 1 <= q <= len(self.questions):
                    return q
        return None

    def _structural_bonus(self, speech: str, question: str) -> float:
        al, ql = speech.lower(), question.lower()
        if "one word" in ql and re.search(r"\b(?:one|single) word\b", al):
            return 0.12
        bonus = 0.0
        if "compare" in ql and re.search(r"\b(?:compare|comparison|versus)\b", al):
            bonus += 0.08
        if ("suggest" in ql or "improve" in ql) and re.search(r"\b(?:suggest|improve|recommend)\b", al):
            bonus += 0.08
        return min(bonus, 0.16)
