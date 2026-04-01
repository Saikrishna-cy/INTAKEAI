import pytest

from convo_backend.discussion_guide.models import (
    GuideLine,
    GuideLineComment,
    LineType,
    ReviewSession,
    ReviewStatus,
)
from convo_backend.discussion_guide.review.comment_service import CommentService


@pytest.fixture
def comment_service():
    return CommentService()


def test_add_comment_success(comment_service):
    session = ReviewSession(
        id="session-1",
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    line = GuideLine(
        id="line-1",
        guide_id="guide-1",
        guide_version_number=1,
        section_id="section-1",
        line_number=1,
        text="What is your role?",
        line_type=LineType.QUESTION,
        anchor_key="question_1",
    )

    comment = comment_service.add_comment(
        session=session,
        line=line,
        comment_text="This question is too broad.",
    )

    assert isinstance(comment, GuideLineComment)
    assert comment.review_session_id == "session-1"
    assert comment.line_id == "line-1"
    assert comment.guide_version_number == 1


def test_add_comment_rejects_submitted_session(comment_service):
    session = ReviewSession(
        id="session-1",
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.SUBMITTED,
    )

    line = GuideLine(
        id="line-1",
        guide_id="guide-1",
        guide_version_number=1,
        section_id="section-1",
        line_number=1,
        text="What is your role?",
        line_type=LineType.QUESTION,
        anchor_key="question_1",
    )

    with pytest.raises(ValueError, match="active review session"):
        comment_service.add_comment(
            session=session,
            line=line,
            comment_text="Comment text",
        )


def test_add_comment_rejects_line_from_other_guide(comment_service):
    session = ReviewSession(
        id="session-1",
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    line = GuideLine(
        id="line-1",
        guide_id="guide-2",
        guide_version_number=1,
        section_id="section-1",
        line_number=1,
        text="What is your role?",
        line_type=LineType.QUESTION,
        anchor_key="question_1",
    )

    with pytest.raises(ValueError, match="does not belong"):
        comment_service.add_comment(
            session=session,
            line=line,
            comment_text="Comment text",
        )


def test_group_comments_by_line(comment_service):
    comments = [
        GuideLineComment(
            id="c1",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-1",
            comment_text="A",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s2",
            line_id="line-1",
            comment_text="B",
        ),
        GuideLineComment(
            id="c3",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-2",
            comment_text="C",
        ),
    ]

    grouped = comment_service.group_comments_by_line(comments)

    assert len(grouped["line-1"]) == 2
    assert len(grouped["line-2"]) == 1


def test_group_comments_by_reviewer(comment_service):
    comments = [
        GuideLineComment(
            id="c1",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-1",
            comment_text="A",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-2",
            comment_text="B",
        ),
        GuideLineComment(
            id="c3",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s2",
            line_id="line-3",
            comment_text="C",
        ),
    ]

    grouped = comment_service.group_comments_by_reviewer(comments)

    assert len(grouped["s1"]) == 2
    assert len(grouped["s2"]) == 1
