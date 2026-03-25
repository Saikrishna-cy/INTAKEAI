"""
Base interfaces for shared LLM providers.

Purpose
-------
Feature modules should depend on stable provider interfaces rather than
vendor-specific SDK behavior.

Initial scope
-------------
This first version defines a minimal text-generation provider interface that
can be reused for:
- chat generation
- summarization
- translation
- structured extraction

Concrete providers
------------------
Concrete providers implement this interface in sibling modules, for example:
- openai_text_provider.py
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class BaseTextProvider(ABC):
    """
    Abstract interface for text-generation capable providers.
    """

    provider_name: str = "unknown"

    @abstractmethod
    async def generate_text(
        self,
        messages: List[Dict[str, str]],
        model: str,
        max_tokens: int,
        temperature: float = 0.3,
        response_format: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Generate text from a chat-style message list.

        Parameters
        ----------
        messages : list[dict[str, str]]
            Provider-friendly chat-style message list.

        model : str
            Concrete model identifier.

        max_tokens : int
            Maximum completion tokens.

        temperature : float, default=0.3
            Generation temperature.

        response_format : dict[str, Any] | None, default=None
            Optional structured-output hint forwarded to providers that support it.
            Example:
                {"type": "json_object"}

        Returns
        -------
        str
            Generated text response.
        """
        raise NotImplementedError
