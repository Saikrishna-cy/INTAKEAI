"""
discussion_guide.versioning.diff_engine
=======================================

Structural diff engine for Discussion Guide versions.

Responsibilities:
- Compare two discussion guides
- Detect added / removed / modified sections
- Detect added / removed / modified questions
- Detect added / removed / modified guide lines

Design principles:
- Deterministic
- Pure comparison logic
- No database access
- No FastAPI dependencies
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    GuideQuestion,
    Section,
)


# ============================================================
# Diff Result Models
# ============================================================

@dataclass
class SectionDiffResult:
    added: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)


@dataclass
class QuestionDiffResult:
    added: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)


@dataclass
class LineDiffResult:
    added: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)


@dataclass
class GuideDiffResult:
    sections: SectionDiffResult
    questions: QuestionDiffResult
    lines: LineDiffResult
    has_changes: bool


# ============================================================
# Diff Engine
# ============================================================

class GuideDiffEngine:
    """
    Compares two discussion guide structures.

    This is the low-level foundation for future:
    - stale review detection
    - changed after approval banners
    - version comparison UI
    """

    def compare_guides(
        self,
        old: DiscussionGuide,
        new: DiscussionGuide,
        old_lines: List[GuideLine] | None = None,
        new_lines: List[GuideLine] | None = None,
    ) -> GuideDiffResult:
        """
        Compare two guides and return a structured diff result.
        """

        section_diff = self.diff_sections(old.sections, new.sections)
        question_diff = self.diff_questions(old.sections, new.sections)
        line_diff = self.diff_lines(old_lines or [], new_lines or [])

        has_changes = any(
            [
                section_diff.added,
                section_diff.removed,
                section_diff.modified,
                question_diff.added,
                question_diff.removed,
                question_diff.modified,
                line_diff.added,
                line_diff.removed,
                line_diff.modified,
            ]
        )

        return GuideDiffResult(
            sections=section_diff,
            questions=question_diff,
            lines=line_diff,
            has_changes=has_changes,
        )

    # --------------------------------------------------------
    # Section diff
    # --------------------------------------------------------

    def diff_sections(
        self,
        old_sections: List[Section],
        new_sections: List[Section],
    ) -> SectionDiffResult:
        """
        Detect added / removed / modified sections.

        Uses section id when available, otherwise section title.
        """

        old_map = {self._section_key(section): section for section in old_sections}
        new_map = {self._section_key(section): section for section in new_sections}

        old_keys = set(old_map.keys())
        new_keys = set(new_map.keys())

        added = sorted(list(new_keys - old_keys))
        removed = sorted(list(old_keys - new_keys))

        modified: List[str] = []

        for shared_key in sorted(old_keys & new_keys):
            old_section = old_map[shared_key]
            new_section = new_map[shared_key]

            if self._section_changed(old_section, new_section):
                modified.append(shared_key)

        return SectionDiffResult(
            added=added,
            removed=removed,
            modified=modified,
        )

    # --------------------------------------------------------
    # Question diff
    # --------------------------------------------------------

    def diff_questions(
        self,
        old_sections: List[Section],
        new_sections: List[Section],
    ) -> QuestionDiffResult:
        """
        Detect added / removed / modified questions.

        Uses question id when available, otherwise normalized text.
        """

        old_questions = self._flatten_questions(old_sections)
        new_questions = self._flatten_questions(new_sections)

        old_map = {self._question_key(question): question for question in old_questions}
        new_map = {self._question_key(question): question for question in new_questions}

        old_keys = set(old_map.keys())
        new_keys = set(new_map.keys())

        added = sorted(list(new_keys - old_keys))
        removed = sorted(list(old_keys - new_keys))

        modified: List[str] = []

        for shared_key in sorted(old_keys & new_keys):
            old_question = old_map[shared_key]
            new_question = new_map[shared_key]

            if self._question_changed(old_question, new_question):
                modified.append(shared_key)

        return QuestionDiffResult(
            added=added,
            removed=removed,
            modified=modified,
        )

    # --------------------------------------------------------
    # Line diff
    # --------------------------------------------------------

    def diff_lines(
        self,
        old_lines: List[GuideLine],
        new_lines: List[GuideLine],
    ) -> LineDiffResult:
        """
        Detect added / removed / modified guide lines.

        Uses anchor_key as the main identity because line review
        stability depends on anchor continuity.
        """

        old_map = {line.anchor_key: line for line in old_lines}
        new_map = {line.anchor_key: line for line in new_lines}

        old_keys = set(old_map.keys())
        new_keys = set(new_map.keys())

        added = sorted(list(new_keys - old_keys))
        removed = sorted(list(old_keys - new_keys))

        modified: List[str] = []

        for shared_key in sorted(old_keys & new_keys):
            old_line = old_map[shared_key]
            new_line = new_map[shared_key]

            if self._line_changed(old_line, new_line):
                modified.append(shared_key)

        return LineDiffResult(
            added=added,
            removed=removed,
            modified=modified,
        )

    # --------------------------------------------------------
    # Internal helpers
    # --------------------------------------------------------

    def _section_key(self, section: Section) -> str:
        return section.id or section.title.strip().lower()

    def _question_key(self, question: GuideQuestion) -> str:
        return question.id or question.text.strip().lower()

    def _flatten_questions(self, sections: List[Section]) -> List[GuideQuestion]:
        questions: List[GuideQuestion] = []

        for section in sections:
            questions.extend(section.questions)

        return questions

    def _section_changed(self, old: Section, new: Section) -> bool:
        return any(
            [
                old.title != new.title,
                old.goal != new.goal,
                old.context != new.context,
                len(old.questions) != len(new.questions),
            ]
        )

    def _question_changed(self, old: GuideQuestion, new: GuideQuestion) -> bool:
        return any(
            [
                old.text != new.text,
                old.is_follow_up != new.is_follow_up,
                old.estimated_seconds != new.estimated_seconds,
            ]
        )

    def _line_changed(self, old: GuideLine, new: GuideLine) -> bool:
        return any(
            [
                old.text != new.text,
                old.line_number != new.line_number,
                old.line_type != new.line_type,
                old.section_id != new.section_id,
            ]
        )