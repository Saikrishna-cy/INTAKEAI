import pytest

from convo_backend.discussion_guide.models import (
    GuideLine,
    GuideLineComment,
    LineType,
    ReviewSession,
    ReviewStatus,
)
from convo_backend.discussion_guide.service import (
    add_line_comment,
    list_comments_for_reviewer,
    list_comments_for_creator,
)


class DummySupabase:
    pass


@pytest.mark.asyncio
async def test_add_line_comment_flow(monkeypatch):
    supabase = DummySupabase()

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

    async def mock_get_review_session(supabase, session_id):
        return session

    async def mock_get_line_by_id(supabase, line_id):
        return line

    async def mock_create_line_comment(supabase, comment):
        return comment

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_session",
        mock_get_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_line_by_id",
        mock_get_line_by_id,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_line_comment",
        mock_create_line_comment,
    )

    comment = await add_line_comment(
        supabase=supabase,
        session_id="session-1",
        line_id="line-1",
        comment_text="Please split this into two questions.",
    )

    assert comment.line_id == "line-1"
    assert comment.review_session_id == "session-1"
    assert comment.guide_version_number == 1


@pytest.mark.asyncio
async def test_list_comments_for_reviewer(monkeypatch):
    supabase = DummySupabase()

    session = ReviewSession(
        id="session-1",
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    comments = [
        GuideLineComment(
            id="c1",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="session-1",
            line_id="line-1",
            comment_text="Comment 1",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="session-1",
            line_id="line-2",
            comment_text="Comment 2",
        ),
    ]

    async def mock_get_review_session(supabase, session_id):
        return session

    async def mock_get_comments_by_review_session(supabase, review_session_id):
        return comments

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_session",
        mock_get_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_comments_by_review_session",
        mock_get_comments_by_review_session,
    )

    result = await list_comments_for_reviewer(
        supabase=supabase,
        review_session_id="session-1",
    )

    assert len(result) == 2
    assert all(comment.guide_version_number == 1 for comment in result)


@pytest.mark.asyncio
async def test_list_comments_for_creator(monkeypatch):
    supabase = DummySupabase()

    class DummyGuide:
        id = "guide-1"

    comments = [
        GuideLineComment(
            id="c1",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="session-1",
            line_id="line-1",
            comment_text="Comment 1",
        ),
        GuideLineComment(
            id="c2",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="session-2",
            line_id="line-1",
            comment_text="Comment 2",
        ),
        GuideLineComment(
            id="c3",
            guide_id="guide-1",
            guide_version_number=1,
            review_session_id="session-1",
            line_id="line-2",
            comment_text="Comment 3",
        ),
    ]

    async def mock_get_guide(supabase, guide_id):
        return DummyGuide()

    async def mock_get_current_review_version_number(supabase, guide_id):
        return 1

    async def mock_get_comments_by_guide(supabase, guide_id, guide_version_number=None):
        assert guide_id == "guide-1"
        assert guide_version_number == 1
        return comments

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide",
        mock_get_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service._get_current_review_version_number",
        mock_get_current_review_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_comments_by_guide",
        mock_get_comments_by_guide,
    )

    summary = await list_comments_for_creator(
        supabase=supabase,
        guide_id="guide-1",
    )

    assert summary["guide_id"] == "guide-1"
    assert summary["guide_version_number"] == 1
    assert len(summary["comments"]) == 3
    assert len(summary["comments_by_line"]["line-1"]) == 2
    assert len(summary["comments_by_reviewer"]["session-1"]) == 2