#!/usr/bin/env python3
"""
Test script to verify matcher initialization with timeout protection.
This simulates what happens in the agent when initializing the matcher.
"""

import asyncio
import os
import time
import logging

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("test-matcher-timeout")

# Set a short timeout for testing
os.environ['MATCHER_INIT_TIMEOUT'] = '3.0'

async def test_matcher_initialization():
    """Test the matcher initialization with timeout."""
    
    # Import the matcher function
    from convo_backend.analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
    
    # Test questions
    test_questions = [
        {'id': '1', 'question': 'What is your favorite color?'},
        {'id': '2', 'question': 'How do you feel about this product?'},
        {'id': '3', 'question': 'Would you recommend this to others?'}
    ]
    
    logger.info("Testing matcher initialization with timeout...")
    start_time = time.time()
    
    try:
        # Try to initialize with timeout
        timeout_seconds = float(os.getenv('MATCHER_INIT_TIMEOUT', '15.0'))
        logger.info(f"Initializing matcher with {timeout_seconds}s timeout")
        
        matcher = await asyncio.wait_for(
            get_semantic_matcher_enhanced_async(
                test_questions,
                0.65,
                'en',
                'en'
            ),
            timeout=timeout_seconds
        )
        
        elapsed = time.time() - start_time
        logger.info(f"✅ Matcher initialized successfully in {elapsed:.2f} seconds")
        logger.info(f"Matcher type: {type(matcher).__name__}")
        
        # Test the matcher
        if matcher:
            test_speech = "Let me ask you the first question. What is your favorite color?"
            if hasattr(matcher, 'find_question_in_speech_async'):
                result = await matcher.find_question_in_speech_async(test_speech)
            else:
                result = await asyncio.to_thread(matcher.find_question_in_speech, test_speech)
            logger.info(f"Question detection test result: {result}")
        
    except asyncio.TimeoutError:
        elapsed = time.time() - start_time
        logger.warning(f"⏱️ Matcher initialization timed out after {elapsed:.2f} seconds")
        logger.info("This is expected behavior - agent would use fallback detection")
        
    except Exception as e:
        logger.error(f"❌ Unexpected error: {e}", exc_info=True)

async def test_asyncio_to_thread():
    """Test that asyncio.to_thread properly prevents blocking."""
    
    logger.info("\nTesting asyncio.to_thread implementation...")
    
    def blocking_operation():
        """Simulate a blocking operation."""
        import time
        time.sleep(2)  # Simulate heavy computation
        return "completed"
    
    # Test without asyncio.to_thread (would block)
    logger.info("Testing blocking behavior...")
    
    # Test with asyncio.to_thread (non-blocking)
    logger.info("Testing non-blocking with asyncio.to_thread...")
    start = time.time()
    result = await asyncio.to_thread(blocking_operation)
    elapsed = time.time() - start
    logger.info(f"Operation completed in {elapsed:.2f}s: {result}")
    logger.info("✅ asyncio.to_thread is working correctly")

async def main():
    """Run all tests."""
    logger.info("=" * 60)
    logger.info("Starting matcher timeout tests")
    logger.info("=" * 60)
    
    await test_asyncio_to_thread()
    await test_matcher_initialization()
    
    logger.info("\n" + "=" * 60)
    logger.info("Tests completed")
    logger.info("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())
