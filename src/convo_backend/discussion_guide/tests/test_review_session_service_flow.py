import pytest
from datetime import datetime

from convo_backend.discussion_guide.service import (
    open_review_session_from_token,
    submit_review_session,
)
from convo_backend.discussion_guide.models import (
    ReviewInvitation,
    ReviewStatus,
    ExternalReviewer,
    ReviewSession,
    GuideLine,
    LineType,
)


class DummySupabase:
    pass


@pytest.mark.asyncio
async def test_open_review_session_from_token(monkeypatch):
    supabase = DummySupabase()

    invitation = ReviewInvitation(
        guide_id="guide-1",
        guide_version_number=1,
        email="reviewer@example.com",
        invited_by="user-1",
        token_hash="dummy",
        status=ReviewStatus.INVITED,
    )

    reviewer = ExternalReviewer(
        guide_id="guide-1",
        guide_version_number=1,
        invitation_id=invitation.id,
        name="Reviewer",
        email="reviewer@example.com",
        accepted_terms_at=datetime.utcnow(),
    )

    session = ReviewSession(
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id=reviewer.id,
        status=ReviewStatus.IN_PROGRESS,
    )

    lines = [
        GuideLine(
            guide_id="guide-1",
            guide_version_number=1,
            section_id="section-1",
            line_number=1,
            text="Section title",
            line_type=LineType.SECTION_TITLE,
            anchor_key="section_title_1",
        )
    ]

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.token_service.hash_token",
        lambda token: "hashed-token",
    )

    async def mock_get_invitation_by_token_hash(supabase, token_hash):
        return invitation

    async def mock_create_or_get_external_reviewer(supabase, reviewer):
        return reviewer

    async def mock_create_or_resume_review_session(supabase, session):
        return session

    async def mock_update_invitation_status(supabase, invitation_id, status):
        return None

    async def mock_get_guide_lines(supabase, guide_id, guide_version_number=None):
        assert guide_id == "guide-1"
        assert guide_version_number == 1
        return lines

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_invitation_by_token_hash",
        mock_get_invitation_by_token_hash,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_or_get_external_reviewer",
        mock_create_or_get_external_reviewer,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_or_resume_review_session",
        mock_create_or_resume_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_update_invitation_status",
        mock_update_invitation_status,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide_lines",
        mock_get_guide_lines,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.invitation_service.validate_invitation_access",
        lambda invitation, raw_token: True,
    )

    result_invitation, result_reviewer, result_session, result_lines = await open_review_session_from_token(
        supabase=supabase,
        token="raw-token",
        name="Reviewer",
        email="reviewer@example.com",
        agreed_terms=True,
    )

    assert result_invitation.guide_id == "guide-1"
    assert result_invitation.guide_version_number == 1
    assert result_reviewer.email == "reviewer@example.com"
    assert result_reviewer.guide_version_number == 1
    assert result_session.status == ReviewStatus.IN_PROGRESS
    assert result_session.guide_version_number == 1
    assert len(result_lines) == 1
    assert result_lines[0].guide_version_number == 1


@pytest.mark.asyncio
async def test_submit_review_session_flow(monkeypatch):
    supabase = DummySupabase()

    session = ReviewSession(
        id="session-1",
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    async def mock_get_review_session(supabase, session_id):
        return session

    async def mock_submit_review_session_repo(supabase, session_id):
        session.status = ReviewStatus.SUBMITTED
        session.submitted_at = datetime.utcnow()
        return session

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_review_session",
        mock_get_review_session,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_submit_review_session",
        mock_submit_review_session_repo,
    )

    updated = await submit_review_session(
        supabase=supabase,
        session_id="session-1",
    )

    assert updated.status == ReviewStatus.SUBMITTED
    assert updated.guide_version_number == 1