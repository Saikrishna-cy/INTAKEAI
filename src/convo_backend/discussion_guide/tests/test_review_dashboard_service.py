import pytest
from datetime import datetime

from convo_backend.discussion_guide.models import (
    DiscussionGuide,
    GuideLine,
    GuideLineComment,
    LineType,
    ReviewInvitation,
    ExternalReviewer,
    ReviewSession,
    ReviewStatus,
)
from convo_backend.discussion_guide.service import get_review_dashboard


class DummySupabase:
    pass


@pytest.mark.asyncio
async def test_get_review_dashboard(monkeypatch):
    supabase = DummySupabase()

    guide = DiscussionGuide(title="Guide", id="guide-1")

    invitations = [
        ReviewInvitation(
            id="inv-1",
            guide_id="guide-1",
            guide_version_number=1,
            email="reviewer1@test.com",
            invited_by="owner",
            token_hash="h1",
            status=ReviewStatus.IN_PROGRESS,
        ),
        ReviewInvitation(
            id="inv-2",
            guide_id="guide-1",
            guide_version_number=1,
            email="reviewer2@test.com",
            invited_by="owner",
            token_hash="h2",
            status=ReviewStatus.INVITED,
        ),
    ]

    reviewers = [
        ExternalReviewer(
            id="rev-1",
            guide_id="guide-1",
            guide_version_number=1,
            invitation_id="inv-1",
            name="Reviewer One",
            email="reviewer1@test.com",
            accepted_terms_at=datetime.utcnow(),
        ),
    ]

    sessions = [
        ReviewSession(
            id="sess-1",
            guide_id="guide-1",
            guide_version_number=1,
            reviewer_id="rev-1",
            status=ReviewStatus.SUBMITTED,
        ),
    ]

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
            review_session_id="sess-1",
            line_id="line-1",
            comment_text="This should be split.",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="sess-1",
            line_id="line-1",
            comment_text="Also too broad.",
        ),
    ]

    async def mock_get_guide(supabase, guide_id):
        return guide

    async def mock_get_current_review_version_number(supabase, guide_id):
        return 1

    async def mock_get_review_summary_for_guide(
        supabase,
        guide_id,
        guide_version_number=None,
    ):
        assert guide_id == "guide-1"
        assert guide_version_number == 1
        return {
            "guide_version_number": 1,
            "invitations": invitations,
            "reviewers": reviewers,
            "sessions": sessions,
            "lines": lines,
            "comments": comments,
        }

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide",
        mock_get_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service._get_current_review_version_number",
        mock_get_current_review_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_summary_for_guide",
        mock_get_review_summary_for_guide,
    )

    summary = await get_review_dashboard(
        supabase=supabase,
        guide_id="guide-1",
    )

    assert summary["guide_id"] == "guide-1"
    assert summary["guide_version_number"] == 1
    assert summary["review_analysis"].total_reviewers == 2
    assert summary["review_analysis"].submitted_reviews == 1
    assert len(summary["reviewers"]) == 2
    assert len(summary["line_comment_counts"]) == 2
    assert summary["line_comment_counts"][0]["comment_count"] == 2
