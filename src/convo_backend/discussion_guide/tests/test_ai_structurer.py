"""
tests.test_ai_structurer
========================

Tests for AI-powered structure normalization.

Goals:
- Validate AI extraction behavior
- Ensure empty input is rejected
- Ensure LLM response handling works
- Prevent real OpenAI API calls via mocking
"""

import pytest

from convo_backend.discussion_guide.ai.ai_structurer import (
    enhance_structure,
)


# ============================================================
# Mock LLM Output
# ============================================================

MOCK_STRUCTURED_OUTPUT = """
## Introduction
Goal: Understand the participant's background
Context: Opening section

What is your role at your company?
Follow-up: How long have you been in this role?

## Product Experience
Goal: Understand initial impressions

What was your first impression of the product?
Follow-up: Why?
""".strip()


# ============================================================
# Test: Successful AI Structuring
# ============================================================

@pytest.mark.asyncio
async def test_ai_structurer_returns_structured_markdown(monkeypatch):
    """
    Ensure enhance_structure returns the expected
    structured output when LLM responds correctly.
    """

    async def mock_call_llm(raw_text: str) -> str:
        return MOCK_STRUCTURED_OUTPUT

    monkeypatch.setattr(
        "convo_backend.discussion_guide.ai.ai_structurer.call_llm",
        mock_call_llm,
    )

    raw_input = """
    introduction
    what is your role
    why
    """

    result = await enhance_structure(raw_input)

    assert "## Introduction" in result
    assert "Goal:" in result
    assert "Follow-up:" in result


# ============================================================
# Test: Empty Input Handling
# ============================================================

@pytest.mark.asyncio
async def test_ai_structurer_rejects_empty_input():
    """
    enhance_structure should reject empty input.
    """

    with pytest.raises(ValueError):
        await enhance_structure("")


# ============================================================
# Test: AI Returning Empty Response
# ============================================================

@pytest.mark.asyncio
async def test_ai_structurer_handles_empty_llm_response(monkeypatch):
    """
    Ensure error is raised when the LLM returns nothing.
    """

    async def mock_call_llm(raw_text: str) -> str:
        return ""

    monkeypatch.setattr(
        "convo_backend.discussion_guide.ai.ai_structurer.call_llm",
        mock_call_llm,
    )

    with pytest.raises(ValueError):
        await enhance_structure("some interview guide text")


# ============================================================
# Test: Preserve Question Formatting
# ============================================================

@pytest.mark.asyncio
async def test_ai_structurer_question_format(monkeypatch):
    """
    Ensure structured output maintains question formatting.
    """

    async def mock_call_llm(raw_text: str) -> str:
        return MOCK_STRUCTURED_OUTPUT

    monkeypatch.setattr(
        "convo_backend.discussion_guide.ai.ai_structurer.call_llm",
        mock_call_llm,
    )

    result = await enhance_structure("random notes")

    lines = result.split("\n")

    questions = [
        line for line in lines
        if line.endswith("?")
    ]

    assert len(questions) >= 2