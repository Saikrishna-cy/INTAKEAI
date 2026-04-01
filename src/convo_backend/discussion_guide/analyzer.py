"""
discussion_guide.analyzer
=========================

Performs structural analysis on a DiscussionGuide.

Responsibilities:
- Count total questions
- Count follow-up questions
- Evaluate section structure quality
- Generate warnings based on rule thresholds
- Summarize creator-facing review feedback

Design principles:
- Deterministic
- Rule-based (extensible)
- No side effects
- No DB / No API / No AI

This module intentionally contains NO runtime or persistence logic.
"""

from collections import Counter, defaultdict
from typing import Dict, List

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideAnalysisResult,
    GuideLine,
    GuideLineComment,
    ReviewAnalysisResult,
    ReviewInvitation,
    ReviewSession,
    ReviewStatus,
    Section,
)


# ============================================================
# Configuration Thresholds (centralized)
# ============================================================

MAX_TOTAL_QUESTIONS = 20
MAX_QUESTIONS_PER_SECTION = 8


# ============================================================
# Public API
# ============================================================


def analyze_guide(guide: DiscussionGuide) -> GuideAnalysisResult:
    """
    Performs structural analysis of a discussion guide.
    """

    total_questions = 0
    total_followups = 0
    warnings: List[str] = []

    for section in guide.sections:
        section_q_count = len(section.questions)
        total_questions += section_q_count

        for q in section.questions:
            if q.is_follow_up:
                total_followups += 1

        section_warnings = _analyze_section(section)
        warnings.extend(section_warnings)

    global_warnings = _analyze_global(total_questions)
    warnings.extend(global_warnings)

    return GuideAnalysisResult(
        total_questions=total_questions,
        total_followups=total_followups,
        warnings=warnings,
    )


def analyze_review_feedback(
    guide: DiscussionGuide,
    lines: List[GuideLine],
    comments: List[GuideLineComment],
    invitations: List[ReviewInvitation] | None = None,
    sessions: List[ReviewSession] | None = None,
) -> ReviewAnalysisResult:
    """
    Summarize creator-facing review feedback.

    Output includes:
    - total reviewers invited
    - total submitted reviews
    - number of commented lines
    - most commented lines
    - simple heuristic for potentially conflicting feedback

    Conflict heuristic:
    A line is marked as potentially conflicting when there are comments
    from at least two distinct review sessions on the same line.
    """

    invitations = invitations or []
    sessions = sessions or []

    comments_by_line: Dict[str, List[GuideLineComment]] = defaultdict(list)
    for comment in comments:
        comments_by_line[comment.line_id].append(comment)

    commented_lines = len(comments_by_line)

    comment_count_by_line = Counter(
        comment.line_id for comment in comments
    )

    if comment_count_by_line:
        max_count = max(comment_count_by_line.values())
        most_commented_lines = [
            line_id
            for line_id, count in comment_count_by_line.items()
            if count == max_count
        ]
    else:
        most_commented_lines = []

    lines_with_conflicting_feedback: List[str] = []
    for line_id, line_comments in comments_by_line.items():
        distinct_sessions = {
            comment.review_session_id for comment in line_comments
        }
        if len(distinct_sessions) >= 2:
            lines_with_conflicting_feedback.append(line_id)

    total_reviewers = len(invitations)

    submitted_reviews = sum(
        1 for session in sessions if session.status == ReviewStatus.SUBMITTED
    )

    return ReviewAnalysisResult(
        total_reviewers=total_reviewers,
        submitted_reviews=submitted_reviews,
        commented_lines=commented_lines,
        most_commented_lines=most_commented_lines,
        lines_with_conflicting_feedback=lines_with_conflicting_feedback,
    )


# ============================================================
# Section-Level Analysis
# ============================================================


def _analyze_section(section: Section) -> List[str]:
    """
    Analyze structural integrity of a single section.
    """

    warnings: List[str] = []

    if not section.goal or not section.goal.strip():
        warnings.append(
            f"Section '{section.title}' has no defined goal."
        )

    question_count = len(section.questions)
    if question_count > MAX_QUESTIONS_PER_SECTION:
        warnings.append(
            f"Section '{section.title}' contains {question_count} questions "
            f"(recommended maximum: {MAX_QUESTIONS_PER_SECTION})."
        )

    return warnings


# ============================================================
# Global-Level Analysis
# ============================================================


def _analyze_global(total_questions: int) -> List[str]:
    """
    Analyze guide-level structural rules.
    """

    warnings: List[str] = []

    if total_questions > MAX_TOTAL_QUESTIONS:
        warnings.append(
            f"Guide contains {total_questions} total questions "
            f"(recommended maximum: {MAX_TOTAL_QUESTIONS})."
        )

    return warnings