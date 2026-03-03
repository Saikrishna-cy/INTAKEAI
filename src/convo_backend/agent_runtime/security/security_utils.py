"""
Security utilities for input validation and data sanitization.
"""

import re
import hashlib
import hmac
import os
from typing import Optional
import logging

logger = logging.getLogger("security-utils")

# Pre-compile PII-detection patterns once at module load (fix #21: avoid per-call recompilation)
_RE_PHONE = re.compile(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b')
_RE_EMAIL = re.compile(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b')
_RE_SSN   = re.compile(r'\b\d{3}-\d{2}-\d{4}\b')
_RE_CARD  = re.compile(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b')


def validate_participant_id(participant_id: str) -> str:
    """
    Validate and sanitize participant ID to prevent injection attacks.

    Args:
        participant_id: Raw participant identifier

    Returns:
        Validated participant ID

    Raises:
        ValueError: If participant ID is invalid
    """
    if not participant_id:
        raise ValueError("Participant ID cannot be empty")

    # Only allow alphanumeric, hyphens, and underscores
    if not re.match(r'^[a-zA-Z0-9\-_]+$', participant_id):
        raise ValueError("Invalid participant ID format")

    # Limit length to prevent DoS
    if len(participant_id) > 100:
        raise ValueError("Participant ID too long")

    return participant_id


def anonymize_participant_id(participant_id: str, salt: Optional[str] = None) -> str:
    """
    Create an anonymized version of participant ID for logging/tracking.
    Uses HMAC-SHA256 with a salt from the HMAC_SALT environment variable.

    Fix #4: Salt is no longer hardcoded — reads from HMAC_SALT env var.
    In production, HMAC_SALT must be set to a strong random secret.

    Args:
        participant_id: Original participant ID
        salt: Override salt (uses HMAC_SALT env var if not provided)

    Returns:
        Anonymized 16-character hex string
    """
    if salt is None:
        salt = os.getenv("HMAC_SALT")
        if not salt:
            env_name = os.getenv("ENV", "development").lower()
            if env_name == "production":
                raise RuntimeError(
                    "HMAC_SALT environment variable is required in production. "
                    "Set it to a strong random secret (e.g. openssl rand -hex 32)."
                )
            # Development-only fallback — warns loudly
            salt = "convo-tracking-v1-dev-only"
            logger.warning(
                "[Security] HMAC_SALT not set — using insecure development salt. "
                "Set HMAC_SALT before deploying to production."
            )

    return hmac.new(
        salt.encode(),
        participant_id.encode(),
        hashlib.sha256
    ).hexdigest()[:16]


def sanitize_for_logging(text: str, max_length: int = 100) -> str:
    """
    Sanitize text for safe logging without PII exposure.

    Fix #14: Strips newlines/carriage-returns before processing to prevent
    log-injection attacks (e.g. fake log lines in multi-line participant speech).

    Args:
        text: Text to sanitize
        max_length: Maximum length to include

    Returns:
        Sanitized text safe for logging
    """
    if not text:
        return "[empty]"

    # Strip newlines FIRST — prevents log-injection via crafted speech
    text = text.replace('\n', ' ').replace('\r', ' ')

    # Remove PII patterns using pre-compiled regexes
    text = _RE_PHONE.sub('[PHONE]', text)
    text = _RE_EMAIL.sub('[EMAIL]', text)
    text = _RE_SSN.sub('[SSN]', text)
    text = _RE_CARD.sub('[CARD]', text)

    # Truncate and add ellipsis if needed
    if len(text) > max_length:
        return text[:max_length] + "..."

    return text


def validate_event_data(data: dict) -> dict:
    """
    Validate and sanitize event data before sending through data channel.

    Args:
        data: Event data dictionary

    Returns:
        Sanitized event data
    """
    required_fields = ['type', 'timestamp']

    for field in required_fields:
        if field not in data:
            raise ValueError(f"Missing required field: {field}")

    # Sanitize participant ID if present
    if 'participantId' in data:
        try:
            data['participantId'] = validate_participant_id(data['participantId'])
            data['anonymousId'] = anonymize_participant_id(data['participantId'])
        except ValueError as e:
            logger.warning(f"Invalid participant ID in event data: {e}")
            data['participantId'] = 'invalid'
            data['anonymousId'] = 'invalid'

    return data
