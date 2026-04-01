"""
discussion_guide.versioning.version_service
===========================================

Version service for Discussion Guide snapshots and comparisons.

Responsibilities:
- Create snapshot payloads
- Restore guide from snapshot payload
- Compare two stored snapshots
- Provide reusable versioning logic above repository layer

Design principles:
- Pure orchestration + transformation
- No direct database access
- No FastAPI dependencies
"""

from __future__ import annotations

from typing import Any, Dict, List

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideQuestion,
    Section,
)
from convo_backend.discussion_guide.parser import build_guide_lines
from convo_backend.discussion_guide.versioning.diff_engine import (
    GuideDiffEngine,
    GuideDiffResult,
)


class VersionService:
    """
    Service wrapper around guide snapshoting and structural comparison.
    """

    def __init__(self, diff_engine: GuideDiffEngine | None = None):
        self.diff_engine = diff_engine or GuideDiffEngine()

    # ========================================================
    # Snapshot creation
    # ========================================================

    def create_version_snapshot(
        self,
        guide: DiscussionGuide,
    ) -> Dict[str, Any]:
        """
        Convert a guide into a serializable snapshot payload.
        """

        return {
            "id": guide.id,
            "title": guide.title,
            "workflow_state": guide.workflow_state.value,
            "raw_markdown": guide.raw_markdown,
            "sections": [
                {
                    "id": section.id,
                    "title": section.title,
                    "goal": section.goal,
                    "context": section.context,
                    "questions": [
                        {
                            "id": question.id,
                            "text": question.text,
                            "is_follow_up": question.is_follow_up,
                            "estimated_seconds": question.estimated_seconds,
                        }
                        for question in section.questions
                    ],
                }
                for section in guide.sections
            ],
        }

    # ========================================================
    # Snapshot restore
    # ========================================================

    def restore_version(
        self,
        snapshot: Dict[str, Any],
    ) -> DiscussionGuide:
        """
        Restore a DiscussionGuide object from a stored snapshot payload.
        """

        sections: List[Section] = []

        for section_data in snapshot.get("sections", []):
            questions = [
                GuideQuestion(
                    id=question_data["id"],
                    text=question_data["text"],
                    is_follow_up=question_data.get("is_follow_up", False),
                    estimated_seconds=question_data.get("estimated_seconds", 90),
                )
                for question_data in section_data.get("questions", [])
            ]

            section = Section(
                id=section_data["id"],
                title=section_data["title"],
                goal=section_data.get("goal"),
                context=section_data.get("context"),
                questions=questions,
            )
            sections.append(section)

        return DiscussionGuide(
            id=snapshot["id"],
            title=snapshot["title"],
            raw_markdown=snapshot.get("raw_markdown"),
            sections=sections,
        )

    # ========================================================
    # Version comparison
    # ========================================================

    def compare_versions(
        self,
        old_snapshot: Dict[str, Any],
        new_snapshot: Dict[str, Any],
    ) -> GuideDiffResult:
        """
        Compare two stored snapshots by restoring them first.
        """

        old_guide = self.restore_version(old_snapshot)
        new_guide = self.restore_version(new_snapshot)

        old_lines = build_guide_lines(old_guide)
        new_lines = build_guide_lines(new_guide)

        return self.diff_engine.compare_guides(
            old=old_guide,
            new=new_guide,
            old_lines=old_lines,
            new_lines=new_lines,
        )