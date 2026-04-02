"""
OpenAI text-generation provider implementation.

Purpose
-------
This file contains the concrete OpenAI API call for standard text generation.
Feature modules should not instantiate the OpenAI client directly.

Scope
-----
Current scope includes generic text generation that can be reused for:
- chat generation
- summarization
- translation
- future structured extraction

Why this matters
----------------
This isolates vendor-specific behavior so future migrations do not require
editing feature runtime code in multiple places.
"""

from __future__ import annotations

import os
from typing import Dict, List

import openai

from convo_backend.llm.providers.base import BaseTextProvider

class OpenAITextProvider(BaseTextProvider):
    """
    Concrete provider for standard text generation via OpenAI chat completions.
    """

    provider_name = "openai"

    def __init__(self) -> None:
        # Keep a per-provider client to avoid cross-test and cross-runtime state
        # leakage from module-level globals while still reusing connections.
        self._client: "openai.AsyncOpenAI | None" = None

    def _get_client(self) -> openai.AsyncOpenAI:
        if self._client is None:
            api_key = os.getenv("OPENAI_API_KEY", "").strip()
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY is not set")
            self._client = openai.AsyncOpenAI(api_key=api_key)
        return self._client

    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        model: str,
        max_tokens: int,
        temperature: float = 0.3,
        response_format: dict | None = None,  # ✅ NEW
    ) -> str:
        client = self._get_client()

        request_payload = dict(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        # ✅ NEW: structured output support
        if response_format:
            request_payload["response_format"] = response_format

        response = await client.chat.completions.create(**request_payload)

        if not response.choices:
            raise RuntimeError("LLM generation returned no choices")

        content = response.choices[0].message.content
        if not content or not content.strip():
            raise RuntimeError("LLM generation returned empty content")

        return content.strip()
