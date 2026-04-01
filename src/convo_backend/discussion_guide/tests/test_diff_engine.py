from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
)
from convo_backend.discussion_guide.parser import build_guide_lines
from convo_backend.discussion_guide.versioning.diff_engine import GuideDiffEngine


def test_compare_guides_detects_question_addition():
    old_guide = DiscussionGuide(
        title="Guide",
        id="guide-1",
        sections=[
            Section(
                id="section-1",
                title="Intro",
                goal="Understand basics",
                context="General context",
                questions=[
                    GuideQuestion(
                        id="q1",
                        text="What is your role?",
                        is_follow_up=False,
                        estimated_seconds=90,
                    )
                ],
            )
        ],
    )

    new_guide = DiscussionGuide(
        title="Guide",
        id="guide-1",
        sections=[
            Section(
                id="section-1",
                title="Intro",
                goal="Understand basics",
                context="General context",
                questions=[
                    GuideQuestion(
                        id="q1",
                        text="What is your role?",
                        is_follow_up=False,
                        estimated_seconds=90,
                    ),
                    GuideQuestion(
                        id="q2",
                        text="How long have you worked there?",
                        is_follow_up=False,
                        estimated_seconds=90,
                    ),
                ],
            )
        ],
    )

    engine = GuideDiffEngine()

    diff = engine.compare_guides(
        old=old_guide,
        new=new_guide,
        old_lines=build_guide_lines(old_guide, guide_version_number=1),
        new_lines=build_guide_lines(new_guide, guide_version_number=2),
    )

    assert diff.has_changes is True
    assert "q2" in diff.questions.added


def test_compare_guides_detects_section_modification():
    old_guide = DiscussionGuide(
        title="Guide",
        id="guide-1",
        sections=[
            Section(
                id="section-1",
                title="Intro",
                goal="Old goal",
                context="Context",
                questions=[],
            )
        ],
    )

    new_guide = DiscussionGuide(
        title="Guide",
        id="guide-1",
        sections=[
            Section(
                id="section-1",
                title="Intro",
                goal="New goal",
                context="Context",
                questions=[],
            )
        ],
    )

    engine = GuideDiffEngine()
    diff = engine.compare_guides(old_guide, new_guide)

    assert diff.has_changes is True
    assert "section-1" in diff.sections.modified
