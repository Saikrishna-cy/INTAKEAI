"""
discussion_guide.review.token_service
=====================================

Secure token generation and verification for external review invitations.

Responsibilities:
- generate review access tokens
- hash raw tokens for persistence
- verify raw token against stored hash

Design principles:
- deterministic hashing
- no raw token persistence
- no DB logic
"""

from __future__ import annotations

import hashlib
import hmac
import secrets


class ReviewTokenService:
    """
    Handles secure token generation and verification for external
    reviewer invitations.
    """

    def generate_token(self) -> str:
        """
        Generate a random URL-safe token.
        """

        return secrets.token_urlsafe(32)

    def hash_token(self, token: str) -> str:
        """
        Hash a raw token before persistence.
        """

        if not token or not token.strip():
            raise ValueError("Token cannot be empty")

        return hashlib.sha256(token.strip().encode("utf-8")).hexdigest()

    def verify_token(self, raw_token: str, stored_hash: str) -> bool:
        """
        Verify a raw token against a stored hash using constant-time comparison.
        """

        if not raw_token or not raw_token.strip():
            return False

        if not stored_hash or not stored_hash.strip():
            return False

        computed_hash = self.hash_token(raw_token)
        return hmac.compare_digest(computed_hash, stored_hash.strip())
