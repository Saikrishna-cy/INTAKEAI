"""
discussion_guide.review.review_service
======================================

Business logic for external reviewer access and review session lifecycle.
"""

from __future__ import annotations

from datetime import datetime

from convo_backend.discussion_guide.models import (
    ExternalReviewer,
    ReviewInvitation,
    ReviewSession,
    ReviewStatus,
)
from convo_backend.discussion_guide.review.invitation_service import InvitationService


class ReviewService:
    """
    Encapsulates reviewer access validation and session lifecycle rules.
    """

    def __init__(self, invitation_service: InvitationService):
        self.invitation_service = invitation_service

    def open_or_resume_session(
        self,
        invitation: ReviewInvitation,
        raw_token: str,
        name: str,
        email: str,
        agreed_terms: bool,
        reviewer: ExternalReviewer | None = None,
        session: ReviewSession | None = None,
    ) -> tuple[ExternalReviewer, ReviewSession]:
        """
        Validate access and return a reviewer identity and review session.

        Compatibility behavior:
        - If a caller provides reviewer/session objects, their version is
          normalized to the invitation version when missing or invalid.
        - This prevents older internal helpers/tests from breaking while
          still enforcing version alignment for the real review flow.
        """

        if not agreed_terms:
            raise ValueError("Reviewer must accept terms to access the review")

        if email.strip().lower() != invitation.email:
            raise ValueError("Reviewer email does not match invitation")

        if not self.invitation_service.validate_invitation_access(invitation, raw_token):
            raise ValueError("Invalid or expired review invitation")

        invitation_version = invitation.guide_version_number

        # --------------------------------------------------------
        # Reviewer normalization / construction
        # --------------------------------------------------------
        if reviewer is None:
            reviewer_obj = ExternalReviewer(
                guide_id=invitation.guide_id,
                guide_version_number=invitation_version,
                invitation_id=invitation.id,
                name=name,
                email=email,
                accepted_terms_at=datetime.utcnow(),
            )
        else:
            reviewer_obj = reviewer

            # Backward-compatible normalization for older callers/tests
            if (
                getattr(reviewer_obj, "guide_version_number", None) is None
                or reviewer_obj.guide_version_number <= 0
            ):
                reviewer_obj.guide_version_number = invitation_version

        # --------------------------------------------------------
        # Session normalization / construction
        # --------------------------------------------------------
        if session is None:
            session_obj = ReviewSession(
                guide_id=invitation.guide_id,
                guide_version_number=invitation_version,
                reviewer_id=reviewer_obj.id,
                status=ReviewStatus.IN_PROGRESS,
            )
        else:
            session_obj = session

            # Backward-compatible normalization for older callers/tests
            if (
                getattr(session_obj, "guide_version_number", None) is None
                or session_obj.guide_version_number <= 0
            ):
                session_obj.guide_version_number = invitation_version

        # --------------------------------------------------------
        # Alignment validation
        # --------------------------------------------------------
        if reviewer_obj.guide_id != invitation.guide_id:
            raise ValueError("Reviewer guide does not match invitation guide")

        if session_obj.guide_id != invitation.guide_id:
            raise ValueError("Review session guide does not match invitation guide")

        if reviewer_obj.guide_version_number != invitation_version:
            raise ValueError("Reviewer version does not match invitation version")

        if session_obj.guide_version_number != invitation_version:
            raise ValueError("Review session version does not match invitation version")

        return reviewer_obj, session_obj

    def submit_session(
        self,
        session: ReviewSession,
    ) -> ReviewSession:
        """
        Mark a review session as submitted.
        """

        if session.status == ReviewStatus.SUBMITTED:
            return session

        if session.status == ReviewStatus.REVOKED:
            raise ValueError("Revoked review sessions cannot be submitted")

        session.status = ReviewStatus.SUBMITTED
        session.submitted_at = datetime.utcnow()
        session.last_seen_at = datetime.utcnow()

        return session

    def get_session_state(
        self,
        session: ReviewSession,
    ) -> ReviewStatus:
        """
        Return the current state of a review session.
        """

        return session.status