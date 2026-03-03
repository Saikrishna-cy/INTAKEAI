"""
Semantic matching package for Convo question detection.

Three matcher variants — all use hybrid BM25 + dense vector scoring:

  EmbeddingSemanticQuestionMatcher   — base, single-language, sync
  EmbeddingSemanticQuestionMatcher   — cross-language-aware (enhanced module)
  UniversalSemanticQuestionMatcher   — provider-agnostic, async

Shared:
  BM25Index  — Okapi BM25 sparse index (no heavy deps, importable alone)

Heavy imports (sentence_transformers, torch) are deferred until first use.
"""

# BM25 has no heavy dependencies — always safe to import directly
from convo_backend.analyze.semantic_matching._bm25 import BM25Index

__all__ = [
    "BM25Index",
    "EmbeddingSemanticQuestionMatcher",
    "UniversalSemanticQuestionMatcher",
    "preload_model",
    "get_semantic_matcher",
    "get_semantic_matcher_enhanced",
    "MatcherSingleton",
]


def __getattr__(name: str):
    """Lazy-load heavy matcher classes only when first accessed."""
    if name in ("EmbeddingSemanticQuestionMatcher", "preload_model"):
        from convo_backend.analyze.semantic_matching.embedding_semantic_matcher import (
            EmbeddingSemanticQuestionMatcher,
            preload_model,
        )
        return locals()[name]

    if name == "UniversalSemanticQuestionMatcher":
        from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import (
            UniversalSemanticQuestionMatcher,
        )
        return UniversalSemanticQuestionMatcher

    if name in ("get_semantic_matcher", "get_semantic_matcher_enhanced", "MatcherSingleton"):
        from convo_backend.analyze.semantic_matching.matcher_singleton import (
            get_semantic_matcher,
            get_semantic_matcher_enhanced,
            MatcherSingleton,
        )
        return locals()[name]

    raise AttributeError(f"module 'convo_backend.analyze.semantic_matching' has no attribute {name!r}")
