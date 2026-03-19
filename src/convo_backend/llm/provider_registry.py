"""
Provider registry for shared LLM capabilities.

Purpose
-------
This module resolves which provider implementation should be used for a given
capability. Feature modules depend on this registry rather than directly on
vendor SDK construction or model-specific wiring.

Current scope
-------------
- chat text generation
- interview memory summarization
- sentiment analysis
- question translation

Design notes
------------
- Resolution is capability-based, not vendor-based.
- Providers are instantiated lazily at call time.
- Unsupported providers fail explicitly and early.
"""

from __future__ import annotations

from convo_backend.llm.model_config import (
    get_chat_provider,
    get_memory_summarization_provider,
    get_sentiment_provider,
    get_translation_provider,
)
from convo_backend.llm.providers.openai_text_provider import OpenAITextProvider


def _resolve_text_provider(provider_name: str):
    """
    Resolve a text-capable provider by name.

    Parameters
    ----------
    provider_name : str
        Configured provider name.

    Returns
    -------
    object
        Provider instance exposing generate_text(...).

    Raises
    ------
    RuntimeError
        If the configured provider is unsupported.
    """
    normalized = (provider_name or "").strip().lower()

    if normalized == "openai":
        return OpenAITextProvider()

    raise RuntimeError(f"Unsupported LLM provider: {provider_name}")


def get_chat_text_provider():
    """
    Resolve the provider instance used for chat text generation.
    """
    return _resolve_text_provider(get_chat_provider())


def get_memory_text_provider():
    """
    Resolve the provider instance used for interview memory summarization.
    """
    return _resolve_text_provider(get_memory_summarization_provider())


def get_sentiment_text_provider():
    """
    Resolve the provider instance used for sentiment analysis.
    """
    return _resolve_text_provider(get_sentiment_provider())


def get_translation_text_provider():
    """
    Resolve the provider instance used for translation.
    """
    return _resolve_text_provider(get_translation_provider())


