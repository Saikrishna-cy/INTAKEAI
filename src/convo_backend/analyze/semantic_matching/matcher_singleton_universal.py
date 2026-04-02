"""
Enhanced singleton pattern for semantic matcher selection.

Purpose
-------
Provide a single entrypoint that can return either:
- the enhanced local matcher
- the universal matcher

Selection is now config-driven through the shared configuration layer so
provider choice is explicit, testable, and easier to reason about.

Why this file changed
---------------------
Previously this module read environment variables directly at import time,
which made matcher selection less centralized and harder to test.

This version:
- resolves matcher/provider choice via shared config helpers
- improves logging around selection decisions
- keeps OpenAI as an implementation detail, not an architecture
- preserves backward compatibility for existing call sites
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import hashlib
import json
import logging
import threading
from typing import Dict, List, Optional, Union

from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import (
    EmbeddingSemanticQuestionMatcher as EnhancedMatcher,
)
from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import (
    UniversalSemanticQuestionMatcher,
)
from convo_backend.llm.model_config import (
    get_embedding_provider,
    should_use_universal_matcher,
)

logger = logging.getLogger("matcher-singleton-universal")

# Explicit thread pool — avoids asyncio default-executor lifecycle issues on newer Python versions.
_MATCHER_THREAD_POOL = concurrent.futures.ThreadPoolExecutor(
    thread_name_prefix="convo-matcher"
)

# Cache for matcher instances.
_MATCHER_CACHE: Dict[str, Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]] = {}
_MATCHER_LOCK = threading.Lock()

# Per-cache-key async init locks for universal matcher initialization.
_ASYNC_INIT_LOCKS: Dict[str, asyncio.Lock] = {}


def _normalize_language(language: Optional[str], fallback: str = "en") -> str:
    """
    Normalize language codes for cache keys and logging.
    """
    return (language or fallback).strip().lower()


def _resolve_matcher_mode() -> tuple[bool, str]:
    """
    Resolve matcher selection from shared configuration.

    Returns
    -------
    tuple[bool, str]
        (should_use_universal, embedding_provider)
    """
    embedding_provider = get_embedding_provider()
    use_universal = should_use_universal_matcher()
    return use_universal, embedding_provider


def _build_cache_key(
    questions: List[Dict],
    similarity_threshold: float,
    participant_language: str,
    study_language: str,
    use_universal: bool,
) -> str:
    """
    Build a stable cache key for matcher reuse.
    """
    questions_json = json.dumps(questions, sort_keys=True)
    cache_material = (
        f"{questions_json}"
        f"|p:{participant_language}"
        f"|s:{study_language}"
        f"|t:{similarity_threshold}"
        f"|u:{use_universal}"
    )
    return hashlib.sha256(cache_material.encode()).hexdigest()


async def _ensure_matcher_initialized(
    matcher: Union[EnhancedMatcher, UniversalSemanticQuestionMatcher],
    cache_key: str,
) -> None:
    """
    Ensure a universal matcher is initialized exactly once per cache key.

    Enhanced/local matchers do not require async initialization here.
    """
    if not isinstance(matcher, UniversalSemanticQuestionMatcher):
        return

    if cache_key not in _ASYNC_INIT_LOCKS:
        _ASYNC_INIT_LOCKS[cache_key] = asyncio.Lock()

    async with _ASYNC_INIT_LOCKS[cache_key]:
        if not matcher._initialized:
            await matcher.initialize()
            provider_name = getattr(matcher.provider, "get_provider_name", lambda: "unknown")()
            logger.info(
                f"[MatcherFactory] Initialized universal matcher "
                f"(provider={provider_name}, cache_key={cache_key[:8]})"
            )


def get_semantic_matcher_enhanced(
    questions: List[Dict],
    similarity_threshold: float = 0.65,
    participant_language: Optional[str] = None,
    study_language: Optional[str] = None,
    precomputed_embeddings: Optional[List[List[float]]] = None,
) -> Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]:
    """
    Get a semantic matcher for the given interview configuration.

    Behavior
    --------
    - Returns a cached matcher when possible.
    - Selects enhanced/local vs universal matcher via shared config.
    - Preserves backward-compatible API shape.

    Parameters
    ----------
    questions : list[dict]
        Question payloads.
    similarity_threshold : float, default=0.65
        Match threshold.
    participant_language : str | None
        Participant language.
    study_language : str | None
        Study/question language.
    precomputed_embeddings : list[list[float]] | None
        Optional precomputed embeddings for universal matcher path.

    Returns
    -------
    EnhancedMatcher | UniversalSemanticQuestionMatcher
    """
    participant_lang = _normalize_language(participant_language, fallback="en")
    study_lang = _normalize_language(study_language, fallback=participant_lang)

    use_universal, embedding_provider = _resolve_matcher_mode()
    cache_key = _build_cache_key(
        questions=questions,
        similarity_threshold=similarity_threshold,
        participant_language=participant_lang,
        study_language=study_lang,
        use_universal=use_universal,
    )

    with _MATCHER_LOCK:
        cached = _MATCHER_CACHE.get(cache_key)
        if cached is not None:
            logger.info(
                f"[MatcherFactory] Reusing cached matcher "
                f"(participant='{participant_lang}', study='{study_lang}', "
                f"use_universal={use_universal}, provider='{embedding_provider}')"
            )
            return cached

        if use_universal:
            logger.info(
                f"[MatcherFactory] Creating universal matcher "
                f"(provider='{embedding_provider}', participant='{participant_lang}', "
                f"study='{study_lang}', threshold={similarity_threshold})"
            )

            matcher: Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]
            matcher = UniversalSemanticQuestionMatcher(
                questions=questions,
                similarity_threshold=similarity_threshold,
                language_code=participant_lang,
                questions_language_code=study_lang,
                precomputed_embeddings=precomputed_embeddings,
            )

            logger.info(
                "[MatcherFactory] Universal matcher created; async initialization "
                "will occur on first async access"
            )
        else:
            logger.info(
                f"[MatcherFactory] Creating enhanced/local matcher "
                f"(provider='local', participant='{participant_lang}', "
                f"study='{study_lang}', threshold={similarity_threshold})"
            )

            matcher = EnhancedMatcher(
                questions=questions,
                similarity_threshold=similarity_threshold,
                language_code=participant_lang,
                questions_language_code=study_lang,
            )

        _MATCHER_CACHE[cache_key] = matcher

        # Limit cache size and clean associated resources.
        if len(_MATCHER_CACHE) > 10:
            oldest_key = next(iter(_MATCHER_CACHE))
            oldest_matcher = _MATCHER_CACHE[oldest_key]

            if isinstance(oldest_matcher, UniversalSemanticQuestionMatcher):
                _t = asyncio.create_task(_cleanup_universal_matcher(oldest_matcher))
                _t.add_done_callback(lambda t: (
                    logger.warning(f"[MatcherFactory] Cleanup task failed: {t.exception()}")
                    if not t.cancelled() and t.exception() else None
                ))

            del _MATCHER_CACHE[oldest_key]
            _ASYNC_INIT_LOCKS.pop(oldest_key, None)

            logger.info(
                f"[MatcherFactory] Evicted oldest matcher cache entry "
                f"(cache_key={oldest_key[:8]})"
            )

        return matcher


async def _cleanup_universal_matcher(matcher: UniversalSemanticQuestionMatcher) -> None:
    """
    Clean up a universal matcher's resources.
    """
    try:
        await matcher.close()
    except Exception as exc:
        logger.warning(f"[MatcherFactory] Error cleaning up universal matcher: {exc}")


def clear_cache() -> None:
    """
    Clear all cached matcher instances.

    Useful for:
    - tests
    - local debugging
    - memory management
    """
    with _MATCHER_LOCK:
        for matcher in _MATCHER_CACHE.values():
            if isinstance(matcher, UniversalSemanticQuestionMatcher):
                _t = asyncio.create_task(_cleanup_universal_matcher(matcher))
                _t.add_done_callback(lambda t: (
                    logger.warning(f"[MatcherFactory] Cleanup task failed: {t.exception()}")
                    if not t.cancelled() and t.exception() else None
                ))

        _MATCHER_CACHE.clear()
        _ASYNC_INIT_LOCKS.clear()
        logger.info("[MatcherFactory] Cleared matcher cache")


async def get_semantic_matcher_enhanced_async(
    questions: List[Dict],
    similarity_threshold: float = 0.65,
    participant_language: Optional[str] = None,
    study_language: Optional[str] = None,
    precomputed_embeddings: Optional[List[List[float]]] = None,
) -> Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]:
    """
    Async wrapper that ensures universal matchers are initialized before return.

    This is the preferred entrypoint in async contexts.
    """
    matcher = await asyncio.wrap_future(
        _MATCHER_THREAD_POOL.submit(
            get_semantic_matcher_enhanced,
            questions,
            similarity_threshold,
            participant_language,
            study_language,
            precomputed_embeddings,
        )
    )

    if isinstance(matcher, UniversalSemanticQuestionMatcher):
        participant_lang = _normalize_language(participant_language, fallback="en")
        study_lang = _normalize_language(study_language, fallback=participant_lang)
        use_universal, _embedding_provider = _resolve_matcher_mode()

        cache_key = _build_cache_key(
            questions=questions,
            similarity_threshold=similarity_threshold,
            participant_language=participant_lang,
            study_language=study_lang,
            use_universal=use_universal,
        )

        await _ensure_matcher_initialized(matcher, cache_key)

    return matcher


def get_semantic_matcher(
    questions: List[Dict],
    similarity_threshold: float = 0.65,
    language_code: Optional[str] = None,
):
    """
    Legacy compatibility wrapper.

    Maps the old single-language signature to the enhanced matcher entrypoint.
    """
    return get_semantic_matcher_enhanced(
        questions=questions,
        similarity_threshold=similarity_threshold,
        participant_language=language_code,
        study_language=language_code,
    )