from convo_backend.discussion_guide.analyzer import analyze_review_feedback
from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    GuideLineComment,
    LineType,
    ReviewInvitation,
    ReviewSession,
    ReviewStatus,
)


def test_analyze_review_feedback_basic():
    guide = DiscussionGuide(title="Guide", id="guide-1")

    lines = [
        GuideLine(
            id="line-1",
            guide_id="guide-1",
            guide_version_number=1,
            section_id="section-1",
            line_number=1,
            text="Question 1?",
            line_type=LineType.QUESTION,
            anchor_key="a1",
        ),
        GuideLine(
            id="line-2",
            guide_id="guide-1",
            guide_version_number=1,
            section_id="section-1",
            line_number=2,
            text="Question 2?",
            line_type=LineType.QUESTION,
            anchor_key="a2",
        ),
    ]

    comments = [
        GuideLineComment(
            id="c1",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-1",
            comment_text="Comment A",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s2",
            line_id="line-1",
            comment_text="Comment B",
        ),
        GuideLineComment(
            id="c3",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="s1",
            line_id="line-2",
            comment_text="Comment C",
        ),
    ]

    invitations = [
        ReviewInvitation(
            id="i1",
            guide_id="guide-1",
            guide_version_number=1,
            email="a@test.com",
            invited_by="owner",
            token_hash="h1",
        ),
        ReviewInvitation(
            id="i2",
            guide_id="guide-1",
            guide_version_number=1,
            email="b@test.com",
            invited_by="owner",
            token_hash="h2",
        ),
    ]

    sessions = [
        ReviewSession(
            id="s1",
            guide_id="guide-1",
            guide_version_number=1,
            reviewer_id="r1",
            status=ReviewStatus.SUBMITTED,
        ),
        ReviewSession(
            id="s2",
            guide_id="guide-1",
            guide_version_number=1,
            reviewer_id="r2",
            status=ReviewStatus.IN_PROGRESS,
        ),
    ]

    result = analyze_review_feedback(
        guide=guide,
        lines=lines,
        comments=comments,
        invitations=invitations,
        sessions=sessions,
    )

    assert result.total_reviewers == 2
    assert result.submitted_reviews == 1
    assert result.commented_lines == 2
    assert "line-1" in result.most_commented_lines
    assert "line-1" in result.lines_with_conflicting_feedback
