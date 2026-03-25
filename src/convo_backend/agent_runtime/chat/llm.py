"""
LLM adapter for Chat Interview Mode.

Purpose
-------
Chat interview mode should use standard text generation, not the voice
RealtimeModel session used by the audio runtime.

This module now acts as a thin feature adapter on top of the shared LLM layer.

It isolates:
- chat message history conversion
- chat-specific request shaping
- backward-compatible assistant reply wrapper

It does NOT directly own:
- vendor client construction
- provider selection logic
- model config defaults across the platform

That shared logic now belongs in:
    convo_backend.llm.*
"""

from __future__ import annotations

from typing import Dict, List

from convo_backend.agent_runtime.chat.models import ChatMessage
from convo_backend.llm.model_config import get_chat_model, get_chat_temperature
from convo_backend.llm.provider_registry import get_chat_text_provider


def build_llm_history(messages: List[ChatMessage]) -> List[Dict[str, str]]:
    """
    Convert internal ChatMessage objects into chat-completions style history.

    Role mapping
    ------------
    - participant -> user
    - assistant   -> assistant
    - system      -> system

    Any unknown role is treated conservatively as "user" so the request
    remains valid and generation does not fail.

    Parameters
    ----------
    messages : list[ChatMessage]
        Internal transport-level chat messages.

    Returns
    -------
    list[dict[str, str]]
        Provider-friendly message list, e.g.
        [
            {"role": "assistant", "content": "..."},
            {"role": "user", "content": "..."},
        ]
    """
    history: List[Dict[str, str]] = []

    role_map = {
        "participant": "user",
        "assistant": "assistant",
        "system": "system",
    }

    for msg in messages:
        role = role_map.get(msg.role, "user")
        content = (msg.content or "").strip()

        # Skip empty messages to avoid sending noisy history to the model
        if not content:
            continue

        history.append({
            "role": role,
            "content": content,
        })

    return history


async def generate_chat_response(
    instructions: str,
    messages: List[ChatMessage],
    model: str | None = None,
    max_tokens: int = 300,
) -> str:
    """
    Generate the assistant's next chat reply via the shared provider layer.

    Parameters
    ----------
    instructions : str
        System instructions for the interviewer. This should already include:
        - base interview prompt
        - chat mode suffix
        - memory context
        - branching context
        - smart-skip context
        as applicable.

    messages : list[ChatMessage]
        Conversation history in internal transport format.

    model : str | None, default=None
        Optional explicit model override. If omitted, shared config is used.

    max_tokens : int, default=300
        Max completion tokens for the assistant reply.

    Returns
    -------
    str
        Assistant text reply.
    """
    provider = get_chat_text_provider()

    # Treat None / empty / whitespace-only overrides as "not provided"
    selected_model = (
        model.strip()
        if model is not None and model.strip()
        else get_chat_model()
    )

    temperature = get_chat_temperature()

    llm_messages: List[Dict[str, str]] = [
        {"role": "system", "content": instructions.strip()}
    ]
    llm_messages.extend(build_llm_history(messages))

    return await provider.generate_text(
        messages=llm_messages,
        model=selected_model,
        max_tokens=max_tokens,
        temperature=temperature,
    )


async def generate_assistant_reply(
    instructions: str,
    messages: List[ChatMessage],
    model: str | None = None,
    max_tokens: int = 300,
) -> str:
    """
    Backward-compatible wrapper for existing chat runtime call sites.

    Why this still exists
    ---------------------
    session.py and existing tests currently call generate_assistant_reply(...).
    Keeping this wrapper avoids forcing a broad call-site rename during the
    first migration step.

    Compatibility behavior
    ----------------------
    - If `model` is explicitly passed, it overrides shared config.
    - If `model` is omitted, shared config decides, including env overrides
      such as CHAT_INTERVIEW_MODEL.

    Later
    -----
    Once callers are updated, this wrapper can be retired in favor of
    generate_chat_response(...).
    """
    return await generate_chat_response(
        instructions=instructions,
        messages=messages,
        model=model,
        max_tokens=max_tokens,
    )
