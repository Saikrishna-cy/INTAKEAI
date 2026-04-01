# test_analyzer.py

from convo_backend.discussion_guide.analyzer import analyze_guide


def test_warning_for_many_questions(large_guide):
    result = analyze_guide(large_guide)

    assert result.total_questions > 20
    assert len(result.warnings) > 0


def test_section_without_goal_warning(simple_guide):
    # Remove goal manually
    simple_guide.sections[0].goal = None

    result = analyze_guide(simple_guide)

    assert any("goal" in w.lower() for w in result.warnings)