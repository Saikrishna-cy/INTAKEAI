"""
Security utilities for input validation and data sanitization.
"""

import re
import hashlib
import hmac
from typing import Optional
import logging

logger = logging.getLogger("security-utils")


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
    This prevents PII exposure while maintaining uniqueness.
    
    Args:
        participant_id: Original participant ID
        salt: Optional salt for HMAC (uses default if not provided)
        
    Returns:
        Anonymized 16-character hex string
    """
    if salt is None:
        salt = "convo-tracking-v1"  # Default salt, should be from env in production
    
    return hmac.new(
        salt.encode(),
        participant_id.encode(),
        hashlib.sha256
    ).hexdigest()[:16]


def sanitize_for_logging(text: str, max_length: int = 100) -> str:
    """
    Sanitize text for safe logging without PII exposure.
    
    Args:
        text: Text to sanitize
        max_length: Maximum length to include
        
    Returns:
        Sanitized text safe for logging
    """
    if not text:
        return "[empty]"
    
    # Remove potential PII patterns
    # Phone numbers
    text = re.sub(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', '[PHONE]', text)
    # Email addresses
    text = re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', '[EMAIL]', text)
    # SSN-like patterns
    text = re.sub(r'\b\d{3}-\d{2}-\d{4}\b', '[SSN]', text)
    # Credit card-like patterns
    text = re.sub(r'\b\d{4}[\s-]?\d{4}[\s-]?\d{4}[\s-]?\d{4}\b', '[CARD]', text)
    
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
            # Optionally anonymize for data channel
            data['anonymousId'] = anonymize_participant_id(data['participantId'])
        except ValueError as e:
            logger.warning(f"Invalid participant ID: {e}")
            data['participantId'] = 'invalid'
            data['anonymousId'] = 'invalid'
    
    return data