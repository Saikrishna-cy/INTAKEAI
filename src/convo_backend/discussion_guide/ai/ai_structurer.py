"""
discussion_guide.ai_structurer
==============================

AI-powered structural normalization layer.
"""

from typing import Optional
from openai import AsyncOpenAI

from convo_backend.core.dependencies import get_openai_client


# ============================================================
# SYSTEM PROMPT
# ============================================================

SYSTEM_PROMPT = """
You are an expert UX Research Discussion Guide Structuring Assistant.

Your task is to normalize messy interview notes into a STRICT markdown format.

Follow these rules:

1. Every section must start with:
   ## Section Title

2. If missing, add:
   Goal: <short, explicit research goal>
   Context: <optional contextual framing>

3. Questions must:
   - End with a question mark
   - Be on their own line
   - Be clearly separated

4. Follow-up questions should:
   - Start with "Follow-up:"
   - Be directly below their parent question

5. Do NOT add explanations.
6. Do NOT add commentary.
7. Return ONLY clean markdown.

Preserve original wording as much as possible.
If a goal is implicit, infer it conservatively.
"""


# ============================================================
# LLM Boundary (Mockable)
# ============================================================

async def call_llm(raw_text: str) -> str:
    """
    Low-level LLM invocation.

    This function exists to:
    - Isolate OpenAI dependency
    - Enable clean unit test mocking
    - Prevent patching internal client logic
    """

    client: AsyncOpenAI = get_openai_client()

    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0.2,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": raw_text},
        ],
    )

    content: Optional[str] = response.choices[0].message.content
    return content or ""


# ============================================================
# PUBLIC FUNCTION
# ============================================================

async def enhance_structure(raw_text: str) -> str:
    """
    Enhance and normalize discussion guide structure using AI.
    """

    if not raw_text or not raw_text.strip():
        raise ValueError("Raw text cannot be empty.")

    structured_text = await call_llm(raw_text)

    if not structured_text.strip():
        raise ValueError("AI returned empty structured output.")

    return structured_text.strip()