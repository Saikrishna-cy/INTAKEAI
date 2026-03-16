"""
Enhanced singleton pattern that supports both enhanced (local) and universal (OpenAI) matchers.
Provides seamless switching based on configuration with zero breaking changes.
"""

import os
import threading
import asyncio
import concurrent.futures
from typing import Optional, List, Dict, Union
import hashlib
import json
import logging

logger = logging.getLogger("matcher-singleton-universal")

# Explicit thread pool — avoids asyncio's default-executor shutdown issue on Python 3.14+
_MATCHER_THREAD_POOL = concurrent.futures.ThreadPoolExecutor(thread_name_prefix="convo-matcher")

# Configuration
USE_UNIVERSAL_MATCHER = os.getenv("USE_UNIVERSAL_MATCHER", "false").lower() == "true"
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "local")

# Should we use the universal matcher?
SHOULD_USE_UNIVERSAL = USE_UNIVERSAL_MATCHER or EMBEDDING_PROVIDER in ["openai", "hybrid"]

# Import both matcher types
from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher as EnhancedMatcher
from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher

# Cache for matchers
_MATCHER_CACHE: Dict[str, Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]] = {}
_MATCHER_LOCK = threading.Lock()
_ASYNC_INIT_LOCKS: Dict[str, asyncio.Lock] = {}


async def _ensure_matcher_initialized(matcher, cache_key: str):
    """
    Ensure a universal matcher is initialized (async).
    Uses per-matcher locks to prevent duplicate initialization.
    """
    if isinstance(matcher, UniversalSemanticQuestionMatcher):
        # Get or create an async lock for this specific matcher
        if cache_key not in _ASYNC_INIT_LOCKS:
            _ASYNC_INIT_LOCKS[cache_key] = asyncio.Lock()
        
        async with _ASYNC_INIT_LOCKS[cache_key]:
            if not matcher._initialized:
                await matcher.initialize()
                logger.info(f"Initialized universal matcher with provider: {matcher.provider.get_provider_name()}")


def get_semantic_matcher_enhanced(
    questions: List[Dict], 
    similarity_threshold: float = 0.65,
    participant_language: Optional[str] = None,
    study_language: Optional[str] = None,
    precomputed_embeddings: Optional[List[List[float]]] = None,
) -> Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]:
    """
    Get a semantic matcher that handles cross-language scenarios.
    Automatically selects between enhanced (local) and universal (OpenAI) based on configuration.
    
    This function maintains backward compatibility while allowing seamless migration.
    
    Args:
        questions: List of question dictionaries
        similarity_threshold: Base similarity threshold
        participant_language: Language the participant will speak in
        study_language: Language the questions are written in
    
    Returns:
        Matcher instance (either enhanced or universal based on config)
    """
    # Normalize language codes
    participant_lang = (participant_language or 'en').strip().lower()
    study_lang = (study_language or participant_lang).strip().lower()
    
    # Create cache key
    questions_json = json.dumps(questions, sort_keys=True)
    cache_key = hashlib.sha256(
        f"{questions_json}|p:{participant_lang}|s:{study_lang}|t:{similarity_threshold}|u:{SHOULD_USE_UNIVERSAL}".encode()
    ).hexdigest()
    
    # Check cache first (thread-safe)
    with _MATCHER_LOCK:
        if cache_key in _MATCHER_CACHE:
            logger.info(f"Reusing cached matcher: participant='{participant_lang}', study='{study_lang}', universal={SHOULD_USE_UNIVERSAL}")
            return _MATCHER_CACHE[cache_key]
        
        # Create new instance based on configuration
        if SHOULD_USE_UNIVERSAL:
            logger.info(f"Creating universal matcher with provider '{EMBEDDING_PROVIDER}': participant='{participant_lang}', study='{study_lang}'")
            
            matcher = UniversalSemanticQuestionMatcher(
                questions=questions,
                similarity_threshold=similarity_threshold,
                language_code=participant_lang,
                questions_language_code=study_lang,
                precomputed_embeddings=precomputed_embeddings,
            )
            
            # Note: Initialization happens asynchronously when first used
            logger.info("Universal matcher created (will initialize on first use)")
            
        else:
            logger.info(f"Creating enhanced matcher (local): participant='{participant_lang}', study='{study_lang}'")
            
            matcher = EnhancedMatcher(
                questions=questions,
                similarity_threshold=similarity_threshold,
                language_code=participant_lang,
                questions_language_code=study_lang
            )
        
        # Cache the matcher
        _MATCHER_CACHE[cache_key] = matcher
        
        # Limit cache size — evict oldest entry and its associated init lock
        if len(_MATCHER_CACHE) > 10:
            oldest_key = next(iter(_MATCHER_CACHE))
            old_matcher = _MATCHER_CACHE[oldest_key]

            # Clean up universal matcher resources if needed
            if isinstance(old_matcher, UniversalSemanticQuestionMatcher):
                asyncio.create_task(_cleanup_universal_matcher(old_matcher))

            del _MATCHER_CACHE[oldest_key]
            _ASYNC_INIT_LOCKS.pop(oldest_key, None)  # Prevent unbounded lock accumulation
            logger.info("Removed oldest matcher from cache")
        
        return matcher


async def _cleanup_universal_matcher(matcher: UniversalSemanticQuestionMatcher):
    """Clean up a universal matcher's resources."""
    try:
        await matcher.close()
    except Exception as e:
        logger.warning(f"Error cleaning up universal matcher: {e}")


def clear_cache():
    """Clear all cached matchers (useful for testing or memory management)."""
    with _MATCHER_LOCK:
        # Clean up universal matchers
        for matcher in _MATCHER_CACHE.values():
            if isinstance(matcher, UniversalSemanticQuestionMatcher):
                asyncio.create_task(_cleanup_universal_matcher(matcher))
        
        _MATCHER_CACHE.clear()
        _ASYNC_INIT_LOCKS.clear()
        logger.info("Cleared all cached matchers")


# Compatibility wrapper for async initialization
async def get_semantic_matcher_enhanced_async(
    questions: List[Dict], 
    similarity_threshold: float = 0.65,
    participant_language: Optional[str] = None,
    study_language: Optional[str] = None,
    precomputed_embeddings: Optional[List[List[float]]] = None,
) -> Union[EnhancedMatcher, UniversalSemanticQuestionMatcher]:
    """
    Async version that ensures universal matcher is initialized before returning.
    Use this in async contexts for optimal performance.
    """
    # Run the synchronous matcher creation in a thread to avoid blocking the event loop.
    # Use explicit pool to avoid asyncio's default-executor shutdown issue on Python 3.14+.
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
    
    # If it's a universal matcher, ensure it's initialized
    if isinstance(matcher, UniversalSemanticQuestionMatcher):
        # Create cache key for the init lock
        participant_lang = (participant_language or 'en').strip().lower()
        study_lang = (study_language or participant_lang).strip().lower()
        questions_json = json.dumps(questions, sort_keys=True)
        cache_key = hashlib.sha256(
            f"{questions_json}|p:{participant_lang}|s:{study_lang}|t:{similarity_threshold}|u:{SHOULD_USE_UNIVERSAL}".encode()
        ).hexdigest()
        
        await _ensure_matcher_initialized(matcher, cache_key)
    
    return matcher


# For backward compatibility - keep the old function name as an alias
def get_semantic_matcher(questions: List[Dict], similarity_threshold: float = 0.65, language_code: Optional[str] = None):
    """
    Legacy function for backward compatibility.
    Maps to get_semantic_matcher_enhanced with single language parameter.
    """
    return get_semantic_matcher_enhanced(
        questions,
        similarity_threshold,
        participant_language=language_code,
        study_language=language_code
    )
