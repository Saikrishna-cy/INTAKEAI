"""
Centralized model and provider configuration.

Purpose
-------
Provider/model selection must not be hardcoded across feature modules.
This file is the single place where environment-driven LLM configuration
is resolved for the application.

Current capabilities
--------------------
- chat text generation
- interview memory summarization
- sentiment analysis
- question translation
- embedding provider selection
- universal matcher enablement
"""

from __future__ import annotations

import os


def _read_env(name: str, default: str) -> str:
    """
    Read a string environment variable with normalization.
    """
    value = os.getenv(name, "").strip()
    return value if value else default


def _read_float_env(name: str, default: float) -> float:
    """
    Read a float environment variable with fallback.
    """
    raw = os.getenv(name, "").strip()
    if not raw:
        return default

    try:
        return float(raw)
    except ValueError:
        return default


def _read_bool_env(name: str, default: bool) -> bool:
    """
    Read a boolean environment variable with fallback.

    Truthy values:
    - true
    - 1
    - yes
    - on
    """
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"true", "1", "yes", "on"}


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

def get_chat_provider() -> str:
    """
    Resolve the configured provider for chat text generation.

    Resolution order
    ----------------
    1. CHAT_LLM_PROVIDER
    2. LLM_PROVIDER
    3. "openai"
    """
    return _read_env("CHAT_LLM_PROVIDER", _read_env("LLM_PROVIDER", "openai")).lower()


def get_chat_model() -> str:
    """
    Resolve the configured model for chat text generation.

    Resolution order
    ----------------
    1. CHAT_INTERVIEW_MODEL
    2. CHAT_MODEL
    3. "gpt-4o-mini"
    """
    return _read_env("CHAT_INTERVIEW_MODEL", _read_env("CHAT_MODEL", "gpt-4o-mini"))


def get_chat_temperature() -> float:
    """
    Resolve default temperature for chat generation.
    """
    value = _read_float_env("CHAT_TEMPERATURE", 0.3)
    return max(0.0, min(2.0, value))


# ---------------------------------------------------------------------------
# Memory summarization
# ---------------------------------------------------------------------------

def get_memory_summarization_provider() -> str:
    """
    Resolve the configured provider for interview memory summarization.

    Resolution order
    ----------------
    1. MEMORY_SUMMARIZATION_PROVIDER
    2. SUMMARIZATION_PROVIDER
    3. LLM_PROVIDER
    4. "openai"
    """
    return _read_env(
        "MEMORY_SUMMARIZATION_PROVIDER",
        _read_env("SUMMARIZATION_PROVIDER", _read_env("LLM_PROVIDER", "openai")),
    ).lower()


def get_memory_summarization_model() -> str:
    """
    Resolve the configured model for interview memory summarization.

    Resolution order
    ----------------
    1. MEMORY_SUMMARIZATION_MODEL
    2. SUMMARIZATION_MODEL
    3. "gpt-4o-mini"
    """
    return _read_env(
        "MEMORY_SUMMARIZATION_MODEL",
        _read_env("SUMMARIZATION_MODEL", "gpt-4o-mini"),
    )


def get_memory_summarization_temperature() -> float:
    """
    Resolve temperature for interview memory summarization.
    """
    value = _read_float_env("MEMORY_SUMMARIZATION_TEMPERATURE", 0.1)
    return max(0.0, min(2.0, value))


# ---------------------------------------------------------------------------
# Sentiment
# ---------------------------------------------------------------------------

def get_sentiment_provider() -> str:
    """
    Resolve the configured provider for sentiment analysis.

    Resolution order
    ----------------
    1. SENTIMENT_PROVIDER
    2. LLM_PROVIDER
    3. "openai"
    """
    return _read_env("SENTIMENT_PROVIDER", _read_env("LLM_PROVIDER", "openai")).lower()


def get_sentiment_model() -> str:
    """
    Resolve the configured model for sentiment analysis.

    Resolution order
    ----------------
    1. SENTIMENT_MODEL
    2. "gpt-4o-mini"
    """
    return _read_env("SENTIMENT_MODEL", "gpt-4o-mini")


def get_sentiment_temperature() -> float:
    """
    Resolve temperature for sentiment analysis.
    """
    value = _read_float_env("SENTIMENT_TEMPERATURE", 0.1)
    return max(0.0, min(2.0, value))


# ---------------------------------------------------------------------------
# Translation
# ---------------------------------------------------------------------------

def get_translation_provider() -> str:
    """
    Resolve the configured provider for question translation.

    Resolution order
    ----------------
    1. TRANSLATION_PROVIDER
    2. LLM_PROVIDER
    3. "openai"
    """
    return _read_env("TRANSLATION_PROVIDER", _read_env("LLM_PROVIDER", "openai")).lower()


def get_translation_model() -> str:
    """
    Resolve the configured model for question translation.

    Resolution order
    ----------------
    1. TRANSLATION_MODEL
    2. "gpt-4o-mini"
    """
    return _read_env("TRANSLATION_MODEL", "gpt-4o-mini")


def get_translation_temperature() -> float:
    """
    Resolve temperature for translation generation.
    """
    value = _read_float_env("TRANSLATION_TEMPERATURE", 0.3)
    return max(0.0, min(2.0, value))


def is_translation_cached_only_mode() -> bool:
    """
    Whether translation should avoid provider calls and use cached/original text only.

    Resolution
    ----------
    TRANSLATION_CACHED_ONLY=true enables this mode.
    """
    return _read_bool_env("TRANSLATION_CACHED_ONLY", False)


# ---------------------------------------------------------------------------
# Embeddings / matcher selection
# ---------------------------------------------------------------------------

def get_embedding_provider() -> str:
    """
    Resolve the configured embeddings provider.

    Resolution order
    ----------------
    1. EMBEDDING_PROVIDER
    2. "local"
    """
    return _read_env("EMBEDDING_PROVIDER", "local").lower()


def should_use_universal_matcher() -> bool:
    """
    Resolve whether the universal matcher should be used.

    Logic
    -----
    Use the universal matcher when either:
    - USE_UNIVERSAL_MATCHER is explicitly enabled, or
    - the embedding provider requires the universal path.
    """
    provider = get_embedding_provider()
    return use_universal_matcher() or provider in {"openai", "hybrid"}


def use_universal_matcher() -> bool:
    """
    Whether the universal semantic matcher path should be explicitly forced.

    Resolution
    ----------
    USE_UNIVERSAL_MATCHER=true forces the universal matcher path.

    Returns
    -------
    bool
    """
    return _read_bool_env("USE_UNIVERSAL_MATCHER", False)