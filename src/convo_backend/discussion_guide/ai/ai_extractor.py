"""
discussion_guide.ai.ai_extractor
================================

Convert normalized discussion guide markdown into structured JSON.

Pipeline stage:

raw document
    ↓
AI Structurer
    ↓
AI Extractor   ← this module
    ↓
GuideParser
    ↓
GuideAnalyzer
    ↓
DurationEstimator
"""

from typing import Optional, Dict, Any
from openai import AsyncOpenAI

from convo_backend.core.dependencies import get_openai_client


# ============================================================
# SYSTEM PROMPT
# ============================================================

SYSTEM_PROMPT = """
You are an expert qualitative research assistant.

Your task is to convert a structured discussion guide written in markdown
into a machine-readable JSON format.

Rules:

1. Sections start with:
   ## Section Title

2. Sections may contain:
   Goal: <research goal>
   Context: <optional context>

3. Questions:
   - End with a question mark
   - Each question is its own line

4. Follow-up questions start with:
   Follow-up:

5. Group follow-ups under their parent question.

6. Do NOT invent questions.
7. Preserve original wording.

Return STRICT JSON in the following schema:

{
  "sections": [
    {
      "title": "string",
      "goal": "string | null",
      "context": "string | null",
      "questions": [
        {
          "question": "string",
          "followups": ["string"]
        }
      ]
    }
  ]
}
"""


# ============================================================
# LLM Boundary (Mockable)
# ============================================================

async def call_llm(structured_markdown: str) -> str:
    """
    Low-level LLM invocation.

    Isolated for:
    - clean unit testing
    - easy mocking
    - dependency isolation
    """

    client: AsyncOpenAI = get_openai_client()

    response = await client.chat.completions.create(
        model="gpt-4o-mini",
        temperature=0,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": structured_markdown},
        ],
        response_format={"type": "json_object"},
    )

    content: Optional[str] = response.choices[0].message.content
    return content or ""


# ============================================================
# PUBLIC FUNCTION
# ============================================================

async def extract_structure(structured_markdown: str) -> Dict[str, Any]:
    """
    Convert structured markdown discussion guide into JSON.

    Parameters
    ----------
    structured_markdown : str

    Returns
    -------
    dict
        Structured guide representation
    """

    if not structured_markdown or not structured_markdown.strip():
        raise ValueError("Structured markdown cannot be empty.")

    json_output = await call_llm(structured_markdown)

    if not json_output.strip():
        raise ValueError("AI returned empty JSON output.")

    import json

    try:
        parsed = json.loads(json_output)
    except json.JSONDecodeError as exc:
        raise ValueError("AI returned invalid JSON.") from exc

    if "sections" not in parsed:
        raise ValueError("Invalid schema: 'sections' field missing.")

    return parsed