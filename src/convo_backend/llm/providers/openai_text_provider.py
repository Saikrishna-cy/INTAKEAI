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

    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        model: str,
        max_tokens: int,
        temperature: float = 0.3,
    ) -> str:
        """
        Generate text from a chat-style message list.

        Parameters
        ----------
        messages : list[dict[str, str]]
            Chat-completions style message list.

        model : str
            Model identifier.

        max_tokens : int
            Maximum completion tokens.

        temperature : float, default=0.3
            Generation temperature.

        Returns
        -------
        str
            Assistant text response.

        Raises
        ------
        RuntimeError
            If the API key is missing or the provider returns no usable text.
        """
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")

        client = openai.AsyncOpenAI(api_key=api_key)

        response = await client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )

        if not response.choices:
            raise RuntimeError("LLM generation returned no choices")

        content = response.choices[0].message.content
        if not content or not content.strip():
            raise RuntimeError("LLM generation returned empty content")

        return content.strip()