"""
tests.test_parser
=================

Tests for Discussion Guide markdown parser.

Goals:
- Validate markdown → domain model conversion
- Ensure sections are detected correctly
- Ensure questions and follow-ups are parsed
- Verify parser stability with realistic AI output
"""

import pytest

from convo_backend.discussion_guide.parser import parse_discussion_guide


# ============================================================
# Sample AI Structured Guide
# ============================================================

SAMPLE_GUIDE = """
## Introduction
Goal: Understand the participant background
Context: Opening interview questions

What is your role at your company?
Follow-up: How long have you been in that role?

## Product Experience
Goal: Understand initial impressions

What was your first impression of the product?
Follow-up: Why did you feel that way?

What problem were you trying to solve?
"""


# ============================================================
# Test: Basic Parsing
# ============================================================

def test_parser_creates_discussion_guide():

    guide = parse_discussion_guide(SAMPLE_GUIDE)

    assert guide is not None
    assert len(guide.sections) == 2


# ============================================================
# Test: Section Detection
# ============================================================

def test_parser_detects_sections():

    guide = parse_discussion_guide(SAMPLE_GUIDE)

    titles = [section.title for section in guide.sections]

    assert "Introduction" in titles
    assert "Product Experience" in titles


# ============================================================
# Test: Question Extraction
# ============================================================

def test_parser_extracts_questions():

    guide = parse_discussion_guide(SAMPLE_GUIDE)

    questions = []

    for section in guide.sections:
        questions.extend(section.questions)

    assert len(questions) >= 3


# ============================================================
# Test: Follow-up Questions
# ============================================================

def test_parser_detects_followups():
    guide = parse_discussion_guide(SAMPLE_GUIDE)

    followups = []

    for section in guide.sections:
        for question in section.questions:
            if question.is_follow_up:
                followups.append(question)

    assert len(followups) > 0


# ============================================================
# Test: Goal Extraction
# ============================================================

def test_parser_extracts_goals():

    guide = parse_discussion_guide(SAMPLE_GUIDE)

    goals = [
        section.goal
        for section in guide.sections
        if section.goal
    ]

    assert len(goals) == 2


# ============================================================
# Test: Empty Guide Handling
# ============================================================

def test_parser_handles_empty_input():

    with pytest.raises(Exception):
        parse_discussion_guide("")