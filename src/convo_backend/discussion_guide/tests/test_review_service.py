import pytest
from datetime import datetime, timedelta

from convo_backend.discussion_guide.models import (
    ExternalReviewer,
    ReviewStatus,
    ReviewSession,
)
from convo_backend.discussion_guide.review.token_service import ReviewTokenService
from convo_backend.discussion_guide.review.invitation_service import InvitationService
from convo_backend.discussion_guide.review.review_service import ReviewService


@pytest.fixture
def services():
    token_service = ReviewTokenService()
    invitation_service = InvitationService(token_service=token_service)
    review_service = ReviewService(invitation_service=invitation_service)
    return token_service, invitation_service, review_service


def test_open_or_resume_session_success(services):
    _, invitation_service, review_service = services

    invitation, raw_token = invitation_service.create_invitation(
        guide_id="guide-1",
        guide_version_number=1,
        email="reviewer@example.com",
        invited_by="user-1",
        expires_at=datetime.utcnow() + timedelta(days=1),
    )

    reviewer, session = review_service.open_or_resume_session(
        invitation=invitation,
        raw_token=raw_token,
        name="Reviewer One",
        email="reviewer@example.com",
        agreed_terms=True,
    )

    assert reviewer.email == "reviewer@example.com"
    assert reviewer.guide_version_number == 1
    assert session.guide_id == "guide-1"
    assert session.guide_version_number == 1
    assert session.status == ReviewStatus.IN_PROGRESS


def test_open_or_resume_session_rejects_email_mismatch(services):
    _, invitation_service, review_service = services

    invitation, raw_token = invitation_service.create_invitation(
        guide_id="guide-1",
        guide_version_number=1,
        email="reviewer@example.com",
        invited_by="user-1",
    )

    with pytest.raises(ValueError, match="email does not match"):
        review_service.open_or_resume_session(
            invitation=invitation,
            raw_token=raw_token,
            name="Reviewer One",
            email="wrong@example.com",
            agreed_terms=True,
        )


def test_open_or_resume_session_requires_terms(services):
    _, invitation_service, review_service = services

    invitation, raw_token = invitation_service.create_invitation(
        guide_id="guide-1",
        guide_version_number=1,
        email="reviewer@example.com",
        invited_by="user-1",
    )

    with pytest.raises(ValueError, match="accept terms"):
        review_service.open_or_resume_session(
            invitation=invitation,
            raw_token=raw_token,
            name="Reviewer One",
            email="reviewer@example.com",
            agreed_terms=False,
        )


def test_open_or_resume_session_rejects_reviewer_version_mismatch(services):
    _, invitation_service, review_service = services

    invitation, raw_token = invitation_service.create_invitation(
        guide_id="guide-1",
        guide_version_number=2,
        email="reviewer@example.com",
        invited_by="user-1",
    )

    mismatched_reviewer = ExternalReviewer(
        guide_id="guide-1",
        guide_version_number=1,
        invitation_id=invitation.id,
        name="Reviewer One",
        email="reviewer@example.com",
        accepted_terms_at=datetime.utcnow(),
    )

    with pytest.raises(ValueError, match="Reviewer version does not match invitation version"):
        review_service.open_or_resume_session(
            invitation=invitation,
            raw_token=raw_token,
            name="Reviewer One",
            email="reviewer@example.com",
            agreed_terms=True,
            reviewer=mismatched_reviewer,
        )


def test_open_or_resume_session_rejects_session_version_mismatch(services):
    _, invitation_service, review_service = services

    invitation, raw_token = invitation_service.create_invitation(
        guide_id="guide-1",
        guide_version_number=2,
        email="reviewer@example.com",
        invited_by="user-1",
    )

    reviewer = ExternalReviewer(
        guide_id="guide-1",
        guide_version_number=2,
        invitation_id=invitation.id,
        name="Reviewer One",
        email="reviewer@example.com",
        accepted_terms_at=datetime.utcnow(),
    )

    mismatched_session = ReviewSession(
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id=reviewer.id,
        status=ReviewStatus.IN_PROGRESS,
    )

    with pytest.raises(ValueError, match="Review session version does not match invitation version"):
        review_service.open_or_resume_session(
            invitation=invitation,
            raw_token=raw_token,
            name="Reviewer One",
            email="reviewer@example.com",
            agreed_terms=True,
            reviewer=reviewer,
            session=mismatched_session,
        )


def test_submit_session_marks_submitted(services):
    _, _, review_service = services

    session = ReviewSession(
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    updated = review_service.submit_session(session)

    assert updated.status == ReviewStatus.SUBMITTED
    assert updated.submitted_at is not None


def test_get_session_state_returns_status(services):
    _, _, review_service = services

    session = ReviewSession(
        guide_id="guide-1",
        guide_version_number=1,
        reviewer_id="reviewer-1",
        status=ReviewStatus.IN_PROGRESS,
    )

    assert review_service.get_session_state(session) == ReviewStatus.IN_PROGRESS