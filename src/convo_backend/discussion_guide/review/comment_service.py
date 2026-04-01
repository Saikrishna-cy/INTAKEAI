"""
discussion_guide.review.comment_service
=======================================

Business logic for line-level review comments.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Dict, List

from convo_backend.discussion_guide.models import (
    GuideLine,
    GuideLineComment,
    ReviewSession,
    ReviewStatus,
)


class CommentService:
    """
    Encapsulates comment validation and read-side grouping helpers.
    """

    def add_comment(
        self,
        session: ReviewSession,
        line: GuideLine,
        comment_text: str,
    ) -> GuideLineComment:
        """
        Validate and build a GuideLineComment domain object.

        Notes:
        - Comments are only allowed for IN_PROGRESS sessions.
        - The line must belong to the same guide as the session.
        - The line version must match the session version.
        - Defensive getattr-based access is used for clearer failures if an
          older helper/stub passes an incomplete object shape during transition.
        """

        if session.status != ReviewStatus.IN_PROGRESS:
            raise ValueError("Comments can only be added to an active review session")

        session_guide_id = getattr(session, "guide_id", None)
        line_guide_id = getattr(line, "guide_id", None)

        if session_guide_id != line_guide_id:
            raise ValueError(
                "Guide line does not belong to the same guide as the review session"
            )

        session_version = getattr(session, "guide_version_number", None)
        line_version = getattr(line, "guide_version_number", None)

        if session_version is None or session_version <= 0:
            raise ValueError("Review session must include a valid guide version number")

        if line_version is None or line_version <= 0:
            raise ValueError("Guide line must include a valid guide version number")

        if session_version != line_version:
            raise ValueError(
                "Guide line version does not match the review session version"
            )

        return GuideLineComment(
            guide_id=line.guide_id,
            guide_version_number=line.guide_version_number,
            review_session_id=session.id,
            line_id=line.id,
            comment_text=comment_text,
        )

    def list_comments_for_line(
        self,
        line_id: str,
        comments: List[GuideLineComment],
    ) -> List[GuideLineComment]:
        return [comment for comment in comments if comment.line_id == line_id]

    def list_comments_for_guide(
        self,
        guide_id: str,
        comments: List[GuideLineComment],
    ) -> List[GuideLineComment]:
        return [comment for comment in comments if comment.guide_id == guide_id]

    def list_comments_for_reviewer(
        self,
        review_session_id: str,
        comments: List[GuideLineComment],
    ) -> List[GuideLineComment]:
        return [
            comment
            for comment in comments
            if comment.review_session_id == review_session_id
        ]

    def group_comments_by_line(
        self,
        comments: List[GuideLineComment],
    ) -> Dict[str, List[GuideLineComment]]:
        grouped: Dict[str, List[GuideLineComment]] = defaultdict(list)

        for comment in comments:
            grouped[comment.line_id].append(comment)

        return dict(grouped)

    def group_comments_by_reviewer(
        self,
        comments: List[GuideLineComment],
    ) -> Dict[str, List[GuideLineComment]]:
        grouped: Dict[str, List[GuideLineComment]] = defaultdict(list)

        for comment in comments:
            grouped[comment.review_session_id].append(comment)

        return dict(grouped)