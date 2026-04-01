import pytest

from convo_backend.discussion_guide.service import invite_reviewer
from convo_backend.discussion_guide.models import ReviewInvitation


@pytest.fixture
def mock_supabase():
    class DummySupabase:
        pass

    return DummySupabase()


@pytest.mark.asyncio
async def test_invite_reviewer_flow(monkeypatch, mock_supabase):
    async def mock_get_guide(supabase, guide_id):
        class DummyGuide:
            id = guide_id
        return DummyGuide()

    async def mock_get_latest_line_version_number(supabase, guide_id):
        return 1

    async def mock_get_latest_version_number(supabase, guide_id):
        return 1

    async def mock_create_invitation(supabase, invitation):
        return invitation

    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_guide",
        mock_get_guide,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_latest_line_version_number",
        mock_get_latest_line_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_get_latest_version_number",
        mock_get_latest_version_number,
    )
    monkeypatch.setattr(
        "convo_backend.discussion_guide.service.repo_create_review_invitation",
        mock_create_invitation,
    )

    invitation, raw_token = await invite_reviewer(
        supabase=mock_supabase,
        guide_id="guide-1",
        email="test@example.com",
        invited_by="user-1",
    )

    assert isinstance(invitation, ReviewInvitation)
    assert raw_token is not None
    assert invitation.email == "test@example.com"
    assert invitation.guide_version_number == 1
