from __future__ import annotations

from fastapi import APIRouter

from convo_backend.llm.model_config import (
    get_chat_provider,
    get_chat_model,
    get_memory_summarization_provider,
    get_memory_summarization_model,
    get_sentiment_provider,
    get_sentiment_model,
    get_translation_provider,
    get_translation_model,
    get_embedding_provider,
    should_use_universal_matcher,
)

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "convo-backend-api",
        "llm": {
            "chat_provider": get_chat_provider(),
            "chat_model": get_chat_model(),
            "memory_provider": get_memory_summarization_provider(),
            "memory_model": get_memory_summarization_model(),
            "sentiment_provider": get_sentiment_provider(),
            "sentiment_model": get_sentiment_model(),
            "translation_provider": get_translation_provider(),
            "translation_model": get_translation_model(),
            "embedding_provider": get_embedding_provider(),
            "universal_matcher_enabled": should_use_universal_matcher(),
        },
    }