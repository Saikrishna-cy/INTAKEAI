"""
Tests for centralized LLM model/provider configuration.

Why these tests exist
---------------------
model_config.py is now the single source of truth for runtime configuration of:
- chat provider/model/temperature
- memory summarization provider/model/temperature
- sentiment provider/model/temperature
- translation provider/model/temperature
- translation cached-only mode
- embedding provider
- universal matcher activation

These tests verify:
- sane defaults when env vars are absent
- override precedence
- boolean flag parsing
- universal matcher decision logic
"""

from __future__ import annotations

from convo_backend.llm import model_config


def _clear_llm_env(monkeypatch) -> None:
    """
    Remove all config env vars touched by model_config so tests can verify
    true default behavior deterministically.
    """
    env_names = [
        "LLM_PROVIDER",
        "CHAT_LLM_PROVIDER",
        "CHAT_INTERVIEW_MODEL",
        "CHAT_MODEL",
        "CHAT_TEMPERATURE",
        "MEMORY_SUMMARIZATION_PROVIDER",
        "SUMMARIZATION_PROVIDER",
        "MEMORY_SUMMARIZATION_MODEL",
        "SUMMARIZATION_MODEL",
        "MEMORY_SUMMARIZATION_TEMPERATURE",
        "SENTIMENT_PROVIDER",
        "SENTIMENT_MODEL",
        "SENTIMENT_TEMPERATURE",
        "TRANSLATION_PROVIDER",
        "TRANSLATION_MODEL",
        "TRANSLATION_TEMPERATURE",
        "TRANSLATION_CACHED_ONLY",
        "EMBEDDING_PROVIDER",
        "USE_UNIVERSAL_MATCHER",
    ]

    for name in env_names:
        monkeypatch.delenv(name, raising=False)


# ---------------------------------------------------------------------------
# Chat config
# ---------------------------------------------------------------------------


def test_chat_defaults_when_env_missing(monkeypatch) -> None:
    """
    Chat config should fall back to platform defaults when no env vars are set.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.get_chat_provider() == "openai"
    assert model_config.get_chat_model() == "gpt-4o-mini"
    assert model_config.get_chat_temperature() == 0.3


def test_chat_provider_prefers_chat_specific_env_over_global(monkeypatch) -> None:
    """
    CHAT_LLM_PROVIDER should override the more general LLM_PROVIDER.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("CHAT_LLM_PROVIDER", "anthropic")

    assert model_config.get_chat_provider() == "anthropic"


def test_chat_model_prefers_chat_interview_model_over_chat_model(monkeypatch) -> None:
    """
    CHAT_INTERVIEW_MODEL should have precedence over CHAT_MODEL.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("CHAT_MODEL", "fallback-chat-model")
    monkeypatch.setenv("CHAT_INTERVIEW_MODEL", "preferred-chat-interview-model")

    assert model_config.get_chat_model() == "preferred-chat-interview-model"


def test_chat_temperature_uses_default_for_invalid_value(monkeypatch) -> None:
    """
    Invalid numeric env input should not crash config resolution.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("CHAT_TEMPERATURE", "not-a-number")

    assert model_config.get_chat_temperature() == 0.3


def test_chat_temperature_is_clamped_to_safe_range(monkeypatch) -> None:
    """
    Temperatures should be clamped into the supported 0.0-2.0 range.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("CHAT_TEMPERATURE", "5.7")
    assert model_config.get_chat_temperature() == 2.0

    monkeypatch.setenv("CHAT_TEMPERATURE", "-4")
    assert model_config.get_chat_temperature() == 0.0


# ---------------------------------------------------------------------------
# Memory summarization config
# ---------------------------------------------------------------------------


def test_memory_defaults_when_env_missing(monkeypatch) -> None:
    """
    Memory summarization should fall back to shared defaults.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.get_memory_summarization_provider() == "openai"
    assert model_config.get_memory_summarization_model() == "gpt-4o-mini"
    assert model_config.get_memory_summarization_temperature() == 0.1


def test_memory_provider_precedence(monkeypatch) -> None:
    """
    Provider precedence for memory summarization should be:
    MEMORY_SUMMARIZATION_PROVIDER > SUMMARIZATION_PROVIDER > LLM_PROVIDER.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("SUMMARIZATION_PROVIDER", "cohere")
    monkeypatch.setenv("MEMORY_SUMMARIZATION_PROVIDER", "anthropic")

    assert model_config.get_memory_summarization_provider() == "anthropic"


def test_memory_model_precedence(monkeypatch) -> None:
    """
    MEMORY_SUMMARIZATION_MODEL should override SUMMARIZATION_MODEL.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("SUMMARIZATION_MODEL", "summary-fallback")
    monkeypatch.setenv("MEMORY_SUMMARIZATION_MODEL", "memory-summary-preferred")

    assert model_config.get_memory_summarization_model() == "memory-summary-preferred"


# ---------------------------------------------------------------------------
# Sentiment config
# ---------------------------------------------------------------------------


def test_sentiment_defaults_when_env_missing(monkeypatch) -> None:
    """
    Sentiment config should resolve to stable defaults.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.get_sentiment_provider() == "openai"
    assert model_config.get_sentiment_model() == "gpt-4o-mini"
    assert model_config.get_sentiment_temperature() == 0.1


def test_sentiment_provider_prefers_specific_env(monkeypatch) -> None:
    """
    SENTIMENT_PROVIDER should override the general LLM_PROVIDER.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("SENTIMENT_PROVIDER", "anthropic")

    assert model_config.get_sentiment_provider() == "anthropic"


def test_sentiment_temperature_is_clamped(monkeypatch) -> None:
    """
    Sentiment temperature should also respect clamping rules.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("SENTIMENT_TEMPERATURE", "9")
    assert model_config.get_sentiment_temperature() == 2.0

    monkeypatch.setenv("SENTIMENT_TEMPERATURE", "-1")
    assert model_config.get_sentiment_temperature() == 0.0


# ---------------------------------------------------------------------------
# Translation config
# ---------------------------------------------------------------------------


def test_translation_defaults_when_env_missing(monkeypatch) -> None:
    """
    Translation config should resolve to sane defaults.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.get_translation_provider() == "openai"
    assert model_config.get_translation_model() == "gpt-4o-mini"
    assert model_config.get_translation_temperature() == 0.3
    assert model_config.is_translation_cached_only_mode() is False


def test_translation_provider_prefers_specific_env(monkeypatch) -> None:
    """
    TRANSLATION_PROVIDER should override the shared LLM provider.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("TRANSLATION_PROVIDER", "deepl")

    assert model_config.get_translation_provider() == "deepl"


def test_translation_cached_only_mode_true(monkeypatch) -> None:
    """
    TRANSLATION_CACHED_ONLY=true should enable cached-only mode.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("TRANSLATION_CACHED_ONLY", "true")

    assert model_config.is_translation_cached_only_mode() is True


def test_translation_cached_only_mode_false_by_default(monkeypatch) -> None:
    """
    Cached-only mode should remain disabled when unset.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.is_translation_cached_only_mode() is False


# ---------------------------------------------------------------------------
# Embeddings + matcher selection
# ---------------------------------------------------------------------------


def test_embedding_provider_default(monkeypatch) -> None:
    """
    Embeddings should default to local provider unless configured otherwise.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.get_embedding_provider() == "local"


def test_use_universal_matcher_flag_default(monkeypatch) -> None:
    """
    Explicit universal matcher flag should default to False.
    """
    _clear_llm_env(monkeypatch)

    assert model_config.use_universal_matcher() is False


def test_use_universal_matcher_flag_true(monkeypatch) -> None:
    """
    USE_UNIVERSAL_MATCHER=true should force the universal path.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("USE_UNIVERSAL_MATCHER", "true")

    assert model_config.use_universal_matcher() is True


def test_should_use_universal_matcher_false_for_local_provider(monkeypatch) -> None:
    """
    Local embeddings with no explicit force flag should not use the universal matcher.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")

    assert model_config.should_use_universal_matcher() is False


def test_should_use_universal_matcher_true_when_forced(monkeypatch) -> None:
    """
    Explicit force flag should win even when embeddings are local.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "local")
    monkeypatch.setenv("USE_UNIVERSAL_MATCHER", "true")

    assert model_config.should_use_universal_matcher() is True


def test_should_use_universal_matcher_true_for_openai_embeddings(monkeypatch) -> None:
    """
    OpenAI embeddings require the universal matcher path.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "openai")

    assert model_config.should_use_universal_matcher() is True


def test_should_use_universal_matcher_true_for_hybrid_embeddings(monkeypatch) -> None:
    """
    Hybrid embeddings also require the universal matcher path.
    """
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hybrid")

    assert model_config.should_use_universal_matcher() is True