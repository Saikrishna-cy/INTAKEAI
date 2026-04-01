"""
tests.test_line_anchor
======================

Tests for guide line generation and anchor stability.

Goals:
- Validate guide → line conversion
- Ensure line ordering is stable
- Ensure anchor generation is deterministic
- Ensure expected line types are created
"""

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
    LineType,
)
from convo_backend.discussion_guide.parser import build_guide_lines


def make_question(text: str, is_follow_up: bool = False) -> GuideQuestion:
    return GuideQuestion(
        text=text,
        is_follow_up=is_follow_up,
        estimated_seconds=45 if is_follow_up else 90,
    )


def make_sample_guide() -> DiscussionGuide:
    guide = DiscussionGuide(title="Sample Guide")

    section_1 = Section(
        title="Introduction",
        goal="Understand participant background",
        context="Opening warm-up",
        questions=[
            make_question("What is your current role?"),
            make_question("How long have you been in that role?", is_follow_up=True),
        ],
    )

    section_2 = Section(
        title="Product Experience",
        goal="Understand product impressions",
        context="Product usage discussion",
        questions=[
            make_question("What was your first impression of the product?"),
            make_question("Why did you feel that way?", is_follow_up=True),
        ],
    )

    guide.add_section(section_1)
    guide.add_section(section_2)

    return guide


def test_build_guide_lines_creates_expected_number_of_lines():
    guide = make_sample_guide()

    lines = build_guide_lines(guide, guide_version_number=1)

    assert len(lines) == 10


def test_build_guide_lines_preserves_stable_order():
    guide = make_sample_guide()

    lines = build_guide_lines(guide, guide_version_number=1)

    assert [line.line_number for line in lines] == list(range(1, len(lines) + 1))

    assert lines[0].line_type == LineType.SECTION_TITLE
    assert lines[0].text == "Introduction"

    assert lines[1].line_type == LineType.GOAL
    assert lines[1].text == "Understand participant background"

    assert lines[2].line_type == LineType.CONTEXT
    assert lines[2].text == "Opening warm-up"

    assert lines[3].line_type == LineType.QUESTION
    assert lines[3].text == "What is your current role?"

    assert lines[4].line_type == LineType.FOLLOW_UP
    assert lines[4].text == "How long have you been in that role?"


def test_build_guide_lines_generates_deterministic_anchor_keys():
    guide = make_sample_guide()

    lines_first = build_guide_lines(guide, guide_version_number=1)
    lines_second = build_guide_lines(guide, guide_version_number=1)

    first_keys = [line.anchor_key for line in lines_first]
    second_keys = [line.anchor_key for line in lines_second]

    assert first_keys == second_keys


def test_build_guide_lines_assigns_expected_line_types():
    guide = make_sample_guide()

    lines = build_guide_lines(guide, guide_version_number=1)

    assert any(line.line_type == LineType.SECTION_TITLE for line in lines)
    assert any(line.line_type == LineType.GOAL for line in lines)
    assert any(line.line_type == LineType.CONTEXT for line in lines)
    assert any(line.line_type == LineType.QUESTION for line in lines)
    assert any(line.line_type == LineType.FOLLOW_UP for line in lines)


def test_build_guide_lines_links_lines_to_guide_and_section():
    guide = make_sample_guide()

    lines = build_guide_lines(guide, guide_version_number=1)

    assert all(line.guide_id == guide.id for line in lines)
    assert all(line.guide_version_number == 1 for line in lines)
    assert all(line.section_id is not None for line in lines)
