"""
tests.test_duration_estimator
=============================

Tests for the interview duration estimation logic.

Goals:
- Validate duration estimation behavior
- Ensure estimates scale with question count
- Verify estimator handles empty guides safely
"""

import pytest

from convo_backend.discussion_guide.estimator import estimate_duration
from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
)


# ============================================================
# Helper: Create Question
# ============================================================

def create_question(text: str, seconds: int = 90):

    return GuideQuestion(
        text=text,
        is_follow_up=False,
        estimated_seconds=seconds,
    )


# ============================================================
# Helper: Create Section
# ============================================================

def create_section(title: str, questions):

    return Section(
        title=title,
        goal="Test goal",
        context="Test context",
        questions=questions,
    )


# ============================================================
# Test: Basic Duration Estimation
# ============================================================

def test_duration_estimation_basic():

    questions = [
        create_question("What is your role?"),
        create_question("What problems do you solve daily?"),
    ]

    section = create_section("Introduction", questions)

    guide = DiscussionGuide(
        title="Test Guide",
        sections=[section],
    )

    duration = estimate_duration(guide)

    assert duration is not None
    assert duration.total_minutes() > 0


# ============================================================
# Test: Duration Scales With Questions
# ============================================================

def test_duration_increases_with_more_questions():

    short_questions = [
        create_question("Q1?"),
        create_question("Q2?"),
    ]

    long_questions = [
        create_question("Q1?"),
        create_question("Q2?"),
        create_question("Q3?"),
        create_question("Q4?"),
        create_question("Q5?"),
    ]

    short_guide = DiscussionGuide(
        title="Short",
        sections=[create_section("Intro", short_questions)],
    )

    long_guide = DiscussionGuide(
        title="Long",
        sections=[create_section("Intro", long_questions)],
    )

    short_duration = estimate_duration(short_guide)
    long_duration = estimate_duration(long_guide)

    assert long_duration.total_minutes() > short_duration.total_minutes()


# ============================================================
# Test: Multiple Sections
# ============================================================

def test_duration_multiple_sections():

    section1 = create_section(
        "Intro",
        [
            create_question("What is your role?"),
            create_question("How long have you been there?"),
        ],
    )

    section2 = create_section(
        "Product",
        [
            create_question("What do you think about the product?"),
            create_question("What problem does it solve?"),
        ],
    )

    guide = DiscussionGuide(
        title="Multi-section Guide",
        sections=[section1, section2],
    )

    duration = estimate_duration(guide)

    assert duration.total_minutes() > 0


# ============================================================
# Test: Empty Guide Handling
# ============================================================

def test_duration_empty_guide():

    guide = DiscussionGuide(
        title="Empty Guide",
        sections=[],
    )

    duration = estimate_duration(guide)

    assert duration.total_minutes() >= 0