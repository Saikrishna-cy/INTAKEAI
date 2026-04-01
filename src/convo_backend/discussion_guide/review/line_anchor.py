"""
discussion_guide.review.line_anchor
===================================

Builds line-level, reviewable guide representations.

Responsibilities:
- Convert a DiscussionGuide into ordered GuideLine objects
- Generate stable anchor keys for review references
- Normalize line text for deterministic key generation

Design principles:
- Deterministic
- Pure domain helper (no DB / no FastAPI / no API calls)
"""

from __future__ import annotations

from hashlib import sha1
from typing import List

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    LineType,
)


class LineAnchorBuilder:
    """
    Builds a line-addressable representation of a discussion guide.
    """

    def build_lines_from_guide(
        self,
        guide: DiscussionGuide,
        guide_version_number: int = 1,
    ) -> List[GuideLine]:
        """
        Build ordered GuideLine objects from a guide for one exact version.

        Notes:
        - guide_version_number defaults to 1 for backward compatibility with
          older internal helpers/tests/callers that still use the pre-versioned
          call shape.
        - Version-aware persistence/review flows should pass the explicit
          persisted version number.
        """

        if guide_version_number <= 0:
            raise ValueError("guide_version_number must be positive")

        lines: List[GuideLine] = []
        line_number = 1

        for section in guide.sections:
            section_counts = {
                LineType.SECTION_TITLE: 0,
                LineType.GOAL: 0,
                LineType.CONTEXT: 0,
                LineType.QUESTION: 0,
                LineType.FOLLOW_UP: 0,
                LineType.NOTE: 0,
            }

            section_counts[LineType.SECTION_TITLE] += 1
            lines.append(
                GuideLine(
                    guide_id=guide.id,
                    guide_version_number=guide_version_number,
                    section_id=section.id,
                    line_number=line_number,
                    text=section.title,
                    line_type=LineType.SECTION_TITLE,
                    anchor_key=self.make_anchor_key(
                        section_title=section.title,
                        line_type=LineType.SECTION_TITLE,
                        text=section.title,
                        ordinal=section_counts[LineType.SECTION_TITLE],
                    ),
                )
            )
            line_number += 1

            if section.goal:
                section_counts[LineType.GOAL] += 1
                lines.append(
                    GuideLine(
                        guide_id=guide.id,
                        guide_version_number=guide_version_number,
                        section_id=section.id,
                        line_number=line_number,
                        text=section.goal,
                        line_type=LineType.GOAL,
                        anchor_key=self.make_anchor_key(
                            section_title=section.title,
                            line_type=LineType.GOAL,
                            text=section.goal,
                            ordinal=section_counts[LineType.GOAL],
                        ),
                    )
                )
                line_number += 1

            if section.context:
                section_counts[LineType.CONTEXT] += 1
                lines.append(
                    GuideLine(
                        guide_id=guide.id,
                        guide_version_number=guide_version_number,
                        section_id=section.id,
                        line_number=line_number,
                        text=section.context,
                        line_type=LineType.CONTEXT,
                        anchor_key=self.make_anchor_key(
                            section_title=section.title,
                            line_type=LineType.CONTEXT,
                            text=section.context,
                            ordinal=section_counts[LineType.CONTEXT],
                        ),
                    )
                )
                line_number += 1

            for question in section.questions:
                question_type = (
                    LineType.FOLLOW_UP if question.is_follow_up else LineType.QUESTION
                )

                section_counts[question_type] += 1

                lines.append(
                    GuideLine(
                        guide_id=guide.id,
                        guide_version_number=guide_version_number,
                        section_id=section.id,
                        line_number=line_number,
                        text=question.text,
                        line_type=question_type,
                        anchor_key=self.make_anchor_key(
                            section_title=section.title,
                            line_type=question_type,
                            text=question.text,
                            ordinal=section_counts[question_type],
                        ),
                    )
                )
                line_number += 1

        return lines

    def make_anchor_key(
        self,
        section_title: str,
        line_type: LineType,
        text: str,
        ordinal: int,
    ) -> str:
        normalized_section = self.normalize_line_text(section_title)
        normalized_text = self.normalize_line_text(text)

        raw = f"{normalized_section}|{line_type.value}|{ordinal}|{normalized_text}"
        digest = sha1(raw.encode("utf-8")).hexdigest()[:16]

        return f"{line_type.value.lower()}_{digest}"

    def normalize_line_text(self, text: str) -> str:
        return " ".join(text.strip().lower().split())