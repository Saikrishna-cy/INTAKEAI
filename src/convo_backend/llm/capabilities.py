"""
Provider capability metadata.

Purpose
-------
This module describes what each provider supports so that substitutions,
fallbacks, and diagnostics can be handled intentionally rather than implicitly.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderCapabilities:
    """
    Describes the feature support of one LLM provider.
    """
    provider_name: str
    supports_chat_text: bool
    supports_json_output: bool
    supports_translation: bool
    supports_summarization: bool
    supports_sentiment: bool
    supports_embeddings: bool
    latency_tier: str
    cost_tier: str


OPENAI_CAPABILITIES = ProviderCapabilities(
    provider_name="openai",
    supports_chat_text=True,
    supports_json_output=True,
    supports_translation=True,
    supports_summarization=True,
    supports_sentiment=True,
    supports_embeddings=True,
    latency_tier="medium",
    cost_tier="medium",
)


def get_provider_capabilities(provider_name: str) -> ProviderCapabilities:
    """
    Return capabilities for a configured provider.
    """
    normalized = (provider_name or "").strip().lower()

    if normalized == "openai":
        return OPENAI_CAPABILITIES

    raise RuntimeError(f"Unsupported provider capabilities lookup: {provider_name}")