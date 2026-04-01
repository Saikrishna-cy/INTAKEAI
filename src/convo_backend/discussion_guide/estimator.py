"""
discussion_guide.estimator
==========================

Estimates interview duration for a DiscussionGuide.

Responsibilities:
- Compute total estimated time (seconds)
- Apply per-question weighting
- Include section introduction overhead
- Generate warning level based on thresholds

Design principles:
- Deterministic
- Rule-based
- No DB / No API / No AI
- Easily replaceable with ML model in future

This module intentionally contains no persistence or runtime logic.
"""

from typing import Optional

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    DurationEstimate,
)


# ============================================================
# Time Model Configuration (Centralized Constants)
# ============================================================

MAIN_QUESTION_SECONDS = 90
FOLLOWUP_QUESTION_SECONDS = 45
SECTION_INTRO_SECONDS = 30

# Warning thresholds
SOFT_WARNING_THRESHOLD_SECONDS = 45 * 60   # 45 minutes
STRONG_WARNING_THRESHOLD_SECONDS = 60 * 60  # 60 minutes


# ============================================================
# Public API
# ============================================================


def estimate_duration(guide: DiscussionGuide) -> DurationEstimate:
    """
    Estimate total interview duration.

    Logic:
        - Each main question = 90 seconds
        - Each follow-up question = 45 seconds
        - Each section intro = 30 seconds

    Warning levels:
    - <= 45 min → "OK"
    - > 45 min  → "WARNING"
    - > 60 min  → "OVER_LIMIT"

    Args:
        guide: DiscussionGuide domain object

    Returns:
        DurationEstimate
    """

    total_seconds = 0

    # Add section intro time
    section_count = len(guide.sections)
    total_seconds += section_count * SECTION_INTRO_SECONDS

    # Add question time
    for section in guide.sections:
        for question in section.questions:
            if question.is_follow_up:
                total_seconds += FOLLOWUP_QUESTION_SECONDS
            else:
                total_seconds += MAIN_QUESTION_SECONDS

    warning_level = _determine_warning_level(total_seconds)

    return DurationEstimate(
        total_seconds=total_seconds,
        warning_level=warning_level,
    )


# ============================================================
# Internal Helpers
# ============================================================


def _determine_warning_level(total_seconds: int) -> str:
    """
    Determine duration warning severity.

    Returns:
        "OK"
        "WARNING"
        "OVER_LIMIT"
    """

    if total_seconds > STRONG_WARNING_THRESHOLD_SECONDS:
        return "OVER_LIMIT"

    if total_seconds > SOFT_WARNING_THRESHOLD_SECONDS:
        return "WARNING"

    return "OK"