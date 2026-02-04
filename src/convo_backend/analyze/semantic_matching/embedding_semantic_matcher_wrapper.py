"""
Backward-compatible wrapper that seamlessly switches between enhanced (local) and universal (OpenAI) matchers.
This ensures zero breaking changes while allowing gradual migration to OpenAI embeddings.
"""

import os
import logging
from typing import List, Dict, Optional

logger = logging.getLogger("embedding-matcher-wrapper")

# Feature flag to control which implementation to use
USE_UNIVERSAL_MATCHER = os.getenv("USE_UNIVERSAL_MATCHER", "false").lower() == "true"
EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "local")

def get_semantic_matcher_class():
    """
    Get the appropriate matcher class based on configuration.
    Returns the class itself, not an instance.
    """
    if USE_UNIVERSAL_MATCHER or EMBEDDING_PROVIDER in ["openai", "hybrid"]:
        logger.info(f"Using UniversalSemanticQuestionMatcher with provider: {EMBEDDING_PROVIDER}")
        from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
        return UniversalSemanticQuestionMatcher
    else:
        logger.info("Using classic EmbeddingSemanticQuestionMatcher (local only)")
        from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher
        return EmbeddingSemanticQuestionMatcher

def create_semantic_matcher(
    questions: List[Dict], 
    similarity_threshold: float = 0.65,
    language_code: Optional[str] = None,
    questions_language_code: Optional[str] = None
):
    """
    Factory function to create the appropriate matcher instance.
    
    This maintains backward compatibility while allowing seamless migration.
    """
    matcher_class = get_semantic_matcher_class()
    
    # Both classes have the same constructor signature
    return matcher_class(
        questions=questions,
        similarity_threshold=similarity_threshold,
        language_code=language_code,
        questions_language_code=questions_language_code
    )

# For backward compatibility - alias the enhanced matcher 
# This allows existing imports to work without modification
EmbeddingSemanticQuestionMatcher = None

def __getattr__(name):
    """
    Dynamic attribute access for backward compatibility.
    When code imports EmbeddingSemanticQuestionMatcher from this module,
    it gets the appropriate implementation based on configuration.
    """
    if name == "EmbeddingSemanticQuestionMatcher":
        return get_semantic_matcher_class()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

# Preload function for backward compatibility
def preload_model(model_name: Optional[str] = None):
    """
    Preload the model for the currently configured matcher.
    Maintains backward compatibility with existing preload calls.
    """
    if USE_UNIVERSAL_MATCHER or EMBEDDING_PROVIDER in ["openai", "hybrid"]:
        # Universal matcher handles its own initialization
        logger.info("Universal matcher will initialize on first use")
        return None
    else:
        # Use the enhanced matcher's preload
        from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model as enhanced_preload
        return enhanced_preload(model_name)