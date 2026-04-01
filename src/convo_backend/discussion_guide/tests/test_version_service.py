from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    Section,
    GuideQuestion,
)
from convo_backend.discussion_guide.versioning.version_service import VersionService


def test_create_version_snapshot_contains_sections_and_questions():
    guide = DiscussionGuide(
        id="guide-1",
        title="Guide",
        raw_markdown="## Intro\nWhat is your role?",
        sections=[
            Section(
                id="section-1",
                title="Intro",
                goal="Understand basics",
                context="Context",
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

    service = VersionService()
    snapshot = service.create_version_snapshot(guide)

    assert snapshot["id"] == "guide-1"
    assert snapshot["title"] == "Guide"
    assert len(snapshot["sections"]) == 1
    assert snapshot["sections"][0]["id"] == "section-1"
    assert snapshot["sections"][0]["questions"][0]["id"] == "q1"


def test_restore_version_rebuilds_guide():
    snapshot = {
        "id": "guide-1",
        "title": "Guide",
        "workflow_state": "DRAFT",
        "raw_markdown": "## Intro\nWhat is your role?",
        "sections": [
            {
                "id": "section-1",
                "title": "Intro",
                "goal": "Understand basics",
                "context": "Context",
                "questions": [
                    {
                        "id": "q1",
                        "text": "What is your role?",
                        "is_follow_up": False,
                        "estimated_seconds": 90,
                    }
                ],
            }
        ],
    }

    service = VersionService()
    guide = service.restore_version(snapshot)

    assert guide.id == "guide-1"
    assert guide.title == "Guide"
    assert len(guide.sections) == 1
    assert guide.sections[0].id == "section-1"
    assert guide.sections[0].questions[0].id == "q1"


def test_compare_versions_detects_changes(monkeypatch):
    old_snapshot = {
        "id": "guide-1",
        "title": "Guide",
        "workflow_state": "DRAFT",
        "raw_markdown": None,
        "sections": [
            {
                "id": "section-1",
                "title": "Intro",
                "goal": "Goal",
                "context": "Context",
                "questions": [
                    {
                        "id": "q1",
                        "text": "What is your role?",
                        "is_follow_up": False,
                        "estimated_seconds": 90,
                    }
                ],
            }
        ],
    }

    new_snapshot = {
        "id": "guide-1",
        "title": "Guide",
        "workflow_state": "DRAFT",
        "raw_markdown": None,
        "sections": [
            {
                "id": "section-1",
                "title": "Intro",
                "goal": "Goal",
                "context": "Context",
                "questions": [
                    {
                        "id": "q1",
                        "text": "What is your role?",
                        "is_follow_up": False,
                        "estimated_seconds": 90,
                    },
                    {
                        "id": "q2",
                        "text": "How long have you worked there?",
                        "is_follow_up": False,
                        "estimated_seconds": 90,
                    }
                ],
            }
        ],
    }

    from convo_backend.discussion_guide.versioning import version_service as version_service_module

    def mock_build_guide_lines(guide, guide_version_number=1):
        return []

    monkeypatch.setattr(
        version_service_module,
        "build_guide_lines",
        mock_build_guide_lines,
    )

    service = VersionService()
    diff = service.compare_versions(old_snapshot, new_snapshot)

    assert diff.has_changes is True
    assert "q2" in diff.questions.added
