"""
LLM adapter for Chat Interview Mode.

Purpose
-------
Chat interview mode should use standard text generation, not the voice
RealtimeModel session used by the audio runtime.

This module isolates:
- message history conversion
- OpenAI chat-completions calling
- model/config defaults

That keeps model-specific logic out of session orchestration.
"""

from __future__ import annotations

import os
from typing import Dict, List

import openai

from convo_backend.agent_runtime.chat.models import ChatMessage


def build_llm_history(messages: List[ChatMessage]) -> List[Dict[str, str]]:
    """
    Convert internal ChatMessage objects into OpenAI chat-completions format.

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
        OpenAI chat-completions compatible message list, e.g.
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


async def generate_assistant_reply(
    instructions: str,
    messages: List[ChatMessage],
    model: str = "gpt-4o-mini",
    max_tokens: int = 300,
) -> str:
    """
    Generate the assistant's next chat reply using standard text chat-completions.

    Configuration
    -------------
    - Uses CHAT_INTERVIEW_MODEL env override when present
    - Uses OPENAI_API_KEY from environment
    - Uses a low temperature for stable interview behavior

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

    model : str, default="gpt-4o-mini"
        Default fallback model if CHAT_INTERVIEW_MODEL is not set.

    max_tokens : int, default=300
        Max completion tokens for the assistant reply.

    Returns
    -------
    str
        Assistant text reply.

    Raises
    ------
    RuntimeError
        If OPENAI_API_KEY is missing or generation returns no usable text.
    """
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not set")

    selected_model = os.getenv("CHAT_INTERVIEW_MODEL", model).strip() or model

    client = openai.AsyncOpenAI(api_key=api_key)

    history = build_llm_history(messages)

    # Put the interview instructions in the system message so all turns
    # are constrained consistently.
    llm_messages: List[Dict[str, str]] = [
        {"role": "system", "content": instructions.strip()}
    ]
    llm_messages.extend(history)

    response = await client.chat.completions.create(
        model=selected_model,
        messages=llm_messages,
        temperature=0.3,
        max_tokens=max_tokens,
    )

    if not response.choices:
        raise RuntimeError("Chat interview generation returned no choices")

    content = response.choices[0].message.content
    if not content or not content.strip():
        raise RuntimeError("Chat interview generation returned empty assistant content")

    return content.strip()