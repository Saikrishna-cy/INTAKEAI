# test_estimator.py

from convo_backend.discussion_guide.estimator import estimate_duration


def test_duration_calculation(simple_guide):
    duration = estimate_duration(simple_guide)

    # 1 section intro = 30 sec
    # 3 questions (2 main + 1 followup heuristic)
    assert duration.total_seconds > 0
    assert duration.total_seconds >= 30


def test_duration_warning_level(large_guide):
    duration = estimate_duration(large_guide)

    assert duration.warning_level in ["OK", "WARNING", "OVER_LIMIT"]