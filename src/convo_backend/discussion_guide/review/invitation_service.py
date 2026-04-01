"""
discussion_guide.review.invitation_service
==========================================

Business logic for external review invitations.

Responsibilities:
- create new invitations
- validate access against token / status / expiry
- revoke invitations

Design principles:
- no DB logic
- token handling delegated to ReviewTokenService
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from convo_backend.discussion_guide.models import (
    ReviewInvitation,
    ReviewStatus,
)
from convo_backend.discussion_guide.review.token_service import ReviewTokenService


class InvitationService:
    """
    Encapsulates invitation creation and validation rules.
    """

    def __init__(self, token_service: ReviewTokenService):
        self.token_service = token_service

    def create_invitation(
        self,
        guide_id: str,
        email: str,
        invited_by: str,
        guide_version_number: int = 1,
        expires_at: Optional[datetime] = None,
    ) -> tuple[ReviewInvitation, str]:
        """
        Create a new invitation and return the domain object
        plus the raw token that must be delivered externally.

        Backward compatibility:
        - guide_version_number defaults to 1 so older internal helpers/tests
          that still use the pre-versioned call shape do not fail immediately.
        - service.py should still pass the real version explicitly for
          version-scoped review flows.
        """

        raw_token = self.token_service.generate_token()
        token_hash = self.token_service.hash_token(raw_token)

        invitation = ReviewInvitation(
            guide_id=guide_id,
            guide_version_number=guide_version_number,
            email=email,
            invited_by=invited_by,
            token_hash=token_hash,
            status=ReviewStatus.INVITED,
            expires_at=expires_at,
        )

        return invitation, raw_token

    def validate_invitation_access(
        self,
        invitation: ReviewInvitation,
        raw_token: str,
    ) -> bool:
        """
        Validate whether a raw token can access the provided invitation.
        """

        if invitation.status == ReviewStatus.REVOKED:
            return False

        if invitation.expires_at and invitation.expires_at < datetime.utcnow():
            return False

        return self.token_service.verify_token(
            raw_token=raw_token,
            stored_hash=invitation.token_hash,
        )

    def revoke_invitation(
        self,
        invitation: ReviewInvitation,
    ) -> ReviewInvitation:
        """
        Mark an invitation as revoked.
        """

        invitation.status = ReviewStatus.REVOKED
        return invitation
