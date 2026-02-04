#!/usr/bin/env python3
"""
Test Phase 2 implementation for backward compatibility.
Ensures the new universal matcher system doesn't break existing functionality.
"""

import os
import sys
import asyncio
import logging

# Test both with and without the universal matcher
test_configs = [
    {"name": "Legacy (Local Only)", "env": {"EMBEDDING_PROVIDER": "local", "USE_UNIVERSAL_MATCHER": "false"}},
    {"name": "Universal with Local", "env": {"EMBEDDING_PROVIDER": "local", "USE_UNIVERSAL_MATCHER": "true"}},
    {"name": "Universal with OpenAI", "env": {"EMBEDDING_PROVIDER": "openai", "USE_UNIVERSAL_MATCHER": "true"}},
]

async def test_matcher_compatibility():
    """Test that all matcher configurations work correctly."""
    
    print("Testing Phase 2 Backward Compatibility")
    print("=" * 60)
    
    # Test questions
    questions = [
        {'question': 'What do you think of the updated website?', 'order': 0},
        {'question': 'Are there any features that stood out to you?', 'order': 1},
        {'question': 'How would you rate the new website?', 'order': 2}
    ]
    
    results = []
    
    for config in test_configs:
        print(f"\nTesting: {config['name']}")
        print("-" * 40)
        
        # Set environment
        for key, value in config['env'].items():
            os.environ[key] = value
        
        try:
            # Clear any module cache to force reimport with new env
            modules_to_clear = [
                'src.matcher_singleton_universal',
                'src.embedding_semantic_matcher_universal',
                'src.embedding_semantic_matcher_enhanced',
                'src.embeddings.factory',
                'src.embeddings.config'
            ]
            for module in modules_to_clear:
                if module in sys.modules:
                    del sys.modules[module]
            
            # Import the matcher
            from analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
            
            # Create matcher
            matcher = await get_semantic_matcher_enhanced_async(
                questions, 
                0.65,
                participant_language='en',
                study_language='en'
            )
            
            # Test matching
            test_cases = [
                ("What do you think about the updated website?", 1),
                ("Are there features that caught your attention?", 2),
                ("How would you rate this new website design?", 3),
            ]
            
            passed = 0
            failed = 0
            
            for speech, expected in test_cases:
                # Check if matcher has async method
                if hasattr(matcher, 'find_question_in_speech_async'):
                    result = await matcher.find_question_in_speech_async(speech)
                else:
                    # Fallback to sync method
                    result = matcher.find_question_in_speech(speech)
                
                if result == expected:
                    passed += 1
                    print(f"  ✅ Q{expected}: Matched correctly")
                else:
                    failed += 1
                    print(f"  ❌ Q{expected}: Expected {expected}, got {result}")
            
            # Store results
            results.append({
                'config': config['name'],
                'passed': passed,
                'failed': failed,
                'total': len(test_cases)
            })
            
            print(f"  Result: {passed}/{len(test_cases)} passed")
            
            # Clean up if universal matcher
            if hasattr(matcher, 'close'):
                await matcher.close()
                
        except Exception as e:
            print(f"  ❌ ERROR: {e}")
            import traceback
            traceback.print_exc()
            results.append({
                'config': config['name'],
                'error': str(e)
            })
    
    # Summary
    print("\n" + "=" * 60)
    print("COMPATIBILITY TEST SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for result in results:
        if 'error' in result:
            print(f"❌ {result['config']}: ERROR - {result['error']}")
            all_passed = False
        elif result['failed'] > 0:
            print(f"⚠️  {result['config']}: {result['passed']}/{result['total']} passed")
            all_passed = False
        else:
            print(f"✅ {result['config']}: All tests passed")
    
    if all_passed:
        print("\n✅ All configurations are backward compatible!")
    else:
        print("\n⚠️  Some configurations have issues - review above")
    
    return all_passed

async def test_agent_integration():
    """Test that the agent.py changes work correctly."""
    
    print("\n" + "=" * 60)
    print("Testing Agent Integration")
    print("=" * 60)
    
    try:
        # Test import
        print("\n1. Testing agent imports...")
        from agent import entrypoint, warm_up
        print("   ✅ Agent imports successful")
        
        # Test warm_up with different configs
        print("\n2. Testing warm_up function...")
        
        # Test with local embeddings
        os.environ["EMBEDDING_PROVIDER"] = "local"
        await warm_up()
        print("   ✅ Warm-up with local embeddings successful")
        
        # Test with OpenAI (won't actually preload)
        os.environ["EMBEDDING_PROVIDER"] = "openai"
        await warm_up()
        print("   ✅ Warm-up with OpenAI embeddings successful (skips preload)")
        
        print("\n3. Testing singleton import in agent context...")
        # This simulates what happens in the agent
        from analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
        print("   ✅ Singleton import successful")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Agent integration test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_local_agent_wrapper():
    """Test the new local agent wrapper."""
    
    print("\n" + "=" * 60)
    print("Testing Local Agent Wrapper")
    print("=" * 60)
    
    try:
        print("\n1. Testing agent_local.py imports...")
        import agent_local
        print("   ✅ Local agent wrapper imports successful")
        
        print("\n2. Checking request handler...")
        from livekit.agents import JobRequest
        from unittest.mock import Mock
        
        # Create mock request
        mock_room = Mock()
        mock_room.name = "test-room"
        mock_room.metadata = '{"local_agent": true, "source": "test"}'
        
        mock_request = Mock(spec=JobRequest)
        mock_request.room = mock_room
        
        # Test request handler
        result = await agent_local.request_handler(mock_request)
        print(f"   ✅ Request handler works: returned {result}")
        
        return True
        
    except Exception as e:
        print(f"\n❌ Local agent wrapper test failed: {e}")
        return False

async def main():
    # Set up logging
    logging.basicConfig(level=logging.INFO)
    
    print("\n🔍 Phase 2 Implementation Testing")
    print("=" * 60)
    
    # Save original env
    original_env = os.environ.copy()
    
    results = []
    
    # Test 1: Backward compatibility
    print("\n📊 Test 1: Backward Compatibility")
    result = await test_matcher_compatibility()
    results.append(("Backward Compatibility", result))
    
    # Restore env
    os.environ.clear()
    os.environ.update(original_env)
    
    # Test 2: Agent integration
    print("\n📊 Test 2: Agent Integration")
    result = await test_agent_integration()
    results.append(("Agent Integration", result))
    
    # Test 3: Local agent wrapper
    print("\n📊 Test 3: Local Agent Wrapper")
    result = await test_local_agent_wrapper()
    results.append(("Local Agent Wrapper", result))
    
    # Final summary
    print("\n" + "=" * 60)
    print("PHASE 2 IMPLEMENTATION SUMMARY")
    print("=" * 60)
    
    all_passed = True
    for name, passed in results:
        status = "✅ PASSED" if passed else "❌ FAILED"
        print(f"{status}: {name}")
        if not passed:
            all_passed = False
    
    if all_passed:
        print("\n🎉 Phase 2 implementation is complete and working!")
        print("Ready for production deployment with zero breaking changes.")
    else:
        print("\n⚠️  Some tests failed. Please review and fix before deployment.")
    
    return all_passed

if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)