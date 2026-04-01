"""
discussion_guide.parser
=======================

Converts raw Markdown discussion guide text into structured domain objects.

Responsibilities:
- Split sections via Markdown headers (##)
- Extract section-level Goal and Context
- Detect questions
- Identify follow-up questions via heuristics
- Build line-level reviewable guide representations

Design principles:
- Deterministic (no AI here)
- Idempotent parsing
- Pure domain layer (no DB / no FastAPI)
- Safe against messy formatting
"""

from __future__ import annotations

import re
from typing import List, Optional

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
    GuideLine,
)
from convo_backend.discussion_guide.review.line_anchor import LineAnchorBuilder


# ============================================================
# Public API
# ============================================================


def parse_discussion_guide(raw_text: str) -> DiscussionGuide:
    """
    Main entrypoint for parsing.

    Args:
        raw_text: Markdown-formatted discussion guide text.

    Returns:
        DiscussionGuide domain object.

    Raises:
        ValueError if raw_text is empty.
    """

    if not raw_text or not raw_text.strip():
        raise ValueError("raw_text cannot be empty")

    cleaned = raw_text.strip()

    title = _extract_title(cleaned)

    guide = DiscussionGuide(
        title=title,
        raw_markdown=cleaned,
    )

    section_blocks = _extract_sections(cleaned)

    for block in section_blocks:
        section = _parse_section(block)
        guide.add_section(section)

    return guide


def build_guide_lines(
    guide: DiscussionGuide,
    guide_version_number: int = 1,
) -> List[GuideLine]:
    """
    Build ordered, reviewable guide lines from a parsed guide.

    Notes:
    - guide_version_number is version-scoping metadata for review flows.
    - It defaults to 1 for backward compatibility with older internal
      helpers/tests/callers that still use the old call shape.
    - New persistence/review paths should pass the explicit persisted
      guide version number.
    """

    if guide_version_number <= 0:
        raise ValueError("guide_version_number must be positive")

    builder = LineAnchorBuilder()
    return builder.build_lines_from_guide(
        guide=guide,
        guide_version_number=guide_version_number,
    )


# ============================================================
# Section Extraction
# ============================================================


def _extract_title(raw_text: str) -> str:
    """
    Extract top-level title if present.
    """

    lines = raw_text.splitlines()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("##"):
            return stripped[2:].strip()

    return "Untitled Discussion Guide"


def _extract_sections(raw_text: str) -> List[str]:
    """
    Split raw markdown into section blocks.
    """

    pattern = re.compile(r"^##\s+.+$", re.MULTILINE)
    matches = list(pattern.finditer(raw_text))

    if not matches:
        return [raw_text]

    sections: List[str] = []

    for i, match in enumerate(matches):
        start = match.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw_text)
        sections.append(raw_text[start:end].strip())

    return sections


# ============================================================
# Section Parsing
# ============================================================


def _parse_section(section_text: str) -> Section:
    """
    Parse a single section block into a Section object.
    """

    lines = [line.strip() for line in section_text.splitlines() if line.strip()]

    if not lines:
        raise ValueError("Section block is empty")

    header_line = lines[0]

    if header_line.startswith("##"):
        title = header_line.replace("##", "", 1).strip()
        content_lines = lines[1:]
    else:
        title = header_line
        content_lines = lines[1:]

    goal = _extract_prefixed_line(content_lines, "Goal:")
    context = _extract_prefixed_line(content_lines, "Context:")
    questions = _detect_questions(content_lines)

    return Section(
        title=title,
        goal=goal,
        context=context,
        questions=questions,
    )


def _extract_prefixed_line(lines: List[str], prefix: str) -> Optional[str]:
    """
    Extract a line that starts with a given prefix.
    """

    for line in lines:
        if line.lower().startswith(prefix.lower()):
            return line[len(prefix):].strip()

    return None


# ============================================================
# Question Detection
# ============================================================


def _detect_questions(lines: List[str]) -> List[GuideQuestion]:
    """
    Detect questions from content lines.
    """

    questions: List[GuideQuestion] = []

    interrogative_prefixes = (
        "what",
        "why",
        "how",
        "when",
        "where",
        "who",
        "which",
        "can you",
        "could you",
        "would you",
        "do you",
        "did you",
        "have you",
    )

    for line in lines:
        clean = line.strip()

        if not clean:
            continue

        if clean.lower().startswith("goal:") or clean.lower().startswith("context:"):
            continue

        is_question = False

        if clean.endswith("?"):
            is_question = True
        elif clean.lower().startswith(interrogative_prefixes):
            is_question = True

        if not is_question:
            continue

        is_follow_up = _is_follow_up(clean, questions)
        estimated_seconds = 45 if is_follow_up else 90

        questions.append(
            GuideQuestion(
                text=clean,
                is_follow_up=is_follow_up,
                estimated_seconds=estimated_seconds,
            )
        )

    return questions


def _is_follow_up(current_line: str, previous_questions: List[GuideQuestion]) -> bool:
    """
    Determine whether a question is likely a follow-up.
    """

    word_count = len(current_line.split())

    clarifier_patterns = (
        "why",
        "how so",
        "tell me more",
        "can you elaborate",
        "could you elaborate",
        "what do you mean",
        "in what way",
    )

    lower = current_line.lower()

    if word_count <= 7:
        return True

    if any(lower.startswith(pattern) for pattern in clarifier_patterns):
        return True

    if previous_questions and word_count <= 10:
        return True

    return False