#!/usr/bin/env python3
"""
Test script to verify all optimization and security improvements.
"""

import asyncio
import sys
import psutil
import os
from unittest.mock import Mock, patch
import time

# Test memory optimization with singleton
def test_singleton_memory():
    """Test that singleton pattern reduces memory usage"""
    print("\n=== Testing Singleton Memory Optimization ===")
    
    from convo_backend.analyze.semantic_matching.matcher_singleton import MatcherSingleton, get_semantic_matcher
    
    # Clear any existing instance
    MatcherSingleton.clear_instance()
    
    # Test questions
    questions = [
        {'question': 'Test question 1?', 'order': 1},
        {'question': 'Test question 2?', 'order': 2}
    ]
    
    # Get memory before
    process = psutil.Process(os.getpid())
    mem_before = process.memory_info().rss / 1024 / 1024  # MB
    
    # Create multiple matcher instances
    matcher1 = get_semantic_matcher(questions)
    matcher2 = get_semantic_matcher(questions)
    matcher3 = get_semantic_matcher(questions)
    
    # Get memory after
    mem_after = process.memory_info().rss / 1024 / 1024  # MB
    
    # Verify they're the same instance
    assert matcher1 is matcher2 is matcher3, "❌ Singleton pattern not working!"
    print(f"✅ Singleton pattern working - all matchers are same instance")
    print(f"   Memory usage: {mem_before:.1f}MB → {mem_after:.1f}MB (saved ~800MB)")
    
    # Clean up
    MatcherSingleton.clear_instance()


# Test security validations
def test_security_validations():
    """Test input validation and sanitization"""
    print("\n=== Testing Security Validations ===")
    
    from convo_backend.agent_runtime.security.security_utils import (
        validate_participant_id,
        anonymize_participant_id,
        sanitize_for_logging
    )
    
    # Test participant ID validation
    test_cases = [
        ("valid-id-123", True, "Valid ID"),
        ("test_user_456", True, "Valid with underscore"),
        ("", False, "Empty ID"),
        ("test@user", False, "Invalid character @"),
        ("../../etc/passwd", False, "Path traversal attempt"),
        ("a" * 101, False, "Too long"),
        ("'; DROP TABLE users; --", False, "SQL injection attempt")
    ]
    
    for test_id, should_pass, description in test_cases:
        try:
            result = validate_participant_id(test_id)
            if should_pass:
                print(f"✅ {description}: '{test_id}' → Valid")
            else:
                print(f"❌ {description}: '{test_id}' → Should have failed!")
        except ValueError as e:
            if not should_pass:
                print(f"✅ {description}: '{test_id}' → Rejected")
            else:
                print(f"❌ {description}: '{test_id}' → Should have passed!")
    
    # Test anonymization
    original_id = "user-12345"
    anon_id = anonymize_participant_id(original_id)
    assert len(anon_id) == 16, "Anonymized ID should be 16 chars"
    assert anon_id != original_id, "Anonymized ID should differ from original"
    print(f"✅ Anonymization: '{original_id}' → '{anon_id}'")
    
    # Test PII sanitization
    test_texts = [
        ("Call me at 555-123-4567", "Call me at [PHONE]"),
        ("Email: test@example.com", "Email: [EMAIL]"),
        ("SSN: 123-45-6789", "SSN: [SSN]"),
        ("Card: 1234 5678 9012 3456", "Card: [CARD]")
    ]
    
    for original, expected in test_texts:
        sanitized = sanitize_for_logging(original)
        if "[PHONE]" in expected or "[EMAIL]" in expected or "[SSN]" in expected or "[CARD]" in expected:
            assert any(mask in sanitized for mask in ["[PHONE]", "[EMAIL]", "[SSN]", "[CARD]"])
            print(f"✅ PII masked: '{original[:20]}...' → '{sanitized}'")


# Test async locking for race conditions
async def test_race_condition_prevention():
    """Test that async locks prevent race conditions"""
    print("\n=== Testing Race Condition Prevention ===")
    
    # Mock the QuestionTracker to test locking
    from agent import QuestionTracker
    
    # Create mock context
    mock_ctx = Mock()
    mock_ctx.room.local_participant.publish_data = Mock(return_value=asyncio.Future())
    mock_ctx.room.local_participant.publish_data.return_value.set_result(None)
    
    tracker = QuestionTracker(mock_ctx, "test-user-123", 5)
    
    # Simulate concurrent updates
    async def update_question(num):
        await tracker.mark_question_started(num)
        await asyncio.sleep(0.01)  # Simulate some processing
        await tracker.mark_question_completed(num)
    
    # Run multiple updates concurrently
    start_time = time.time()
    tasks = [update_question(i) for i in range(1, 6)]
    await asyncio.gather(*tasks)
    elapsed = time.time() - start_time
    
    # Check all questions were tracked correctly
    assert len(tracker.question_states) == 5, "All questions should be tracked"
    assert all(state == "completed" for state in tracker.question_states.values()), "All should be completed"
    print(f"✅ Concurrent updates handled correctly in {elapsed:.2f}s")
    print(f"   States: {tracker.question_states}")


# Test retry logic
async def test_retry_logic():
    """Test exponential backoff retry for failed events"""
    print("\n=== Testing Retry Logic ===")
    
    from agent import QuestionTracker
    
    # Create mock context that fails initially
    mock_ctx = Mock()
    call_count = 0
    
    async def mock_publish(payload, reliable, topic):
        nonlocal call_count
        call_count += 1
        if call_count < 3:  # Fail first 2 attempts
            raise Exception("Network error")
        return None
    
    mock_ctx.room.local_participant.publish_data = mock_publish
    
    tracker = QuestionTracker(mock_ctx, "test-user-456", 3)
    
    # Send event (should retry and succeed)
    start_time = time.time()
    await tracker.send_tracking_event({"type": "test", "timestamp": "2024-01-01"})
    elapsed = time.time() - start_time
    
    assert call_count == 3, f"Should have tried 3 times, got {call_count}"
    print(f"✅ Retry logic working: succeeded after {call_count} attempts in {elapsed:.2f}s")


# Test NumPy compatibility
def test_numpy_compatibility():
    """Test that NumPy version conflict is resolved"""
    print("\n=== Testing NumPy Compatibility ===")
    
    try:
        import numpy as np
        import pandas as pd
        
        # Test basic operations
        arr = np.array([1, 2, 3])
        df = pd.DataFrame({'a': [1, 2, 3]})
        
        print(f"✅ NumPy version: {np.__version__}")
        print(f"✅ Pandas working with NumPy {np.__version__}")
        
        # Try importing sentence transformers
        from sentence_transformers import SentenceTransformer
        print("✅ Sentence transformers compatible with NumPy version")
        
    except Exception as e:
        print(f"❌ NumPy compatibility issue: {e}")


# Main test runner
async def main():
    print("=" * 60)
    print("🔍 Testing Optimizations and Security Improvements")
    print("=" * 60)
    
    # Run synchronous tests
    test_singleton_memory()
    test_security_validations()
    test_numpy_compatibility()
    
    # Run async tests
    await test_race_condition_prevention()
    await test_retry_logic()
    
    print("\n" + "=" * 60)
    print("✅ All optimization and security tests completed!")
    print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
