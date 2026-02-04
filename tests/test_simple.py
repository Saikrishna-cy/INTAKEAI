#!/usr/bin/env python3
"""
Simple test to verify the OpenAI integration is working.
Run this to test your setup.
"""

import os
import asyncio
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv(dotenv_path=".env.local")

async def test_local_embeddings():
    """Test that local embeddings still work (current production)."""
    print("\n1️⃣  Testing LOCAL embeddings (current production)")
    print("-" * 50)
    
    # Force local provider
    os.environ["EMBEDDING_PROVIDER"] = "local"
    
    try:
        from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher
        
        questions = [
            {'question': 'What do you think of the website?', 'order': 0},
            {'question': 'Any features that stood out?', 'order': 1},
        ]
        
        matcher = EmbeddingSemanticQuestionMatcher(
            questions, 
            similarity_threshold=0.65,
            language_code='en',
            questions_language_code='en'
        )
        
        # Test matching
        result = matcher.find_question_in_speech("What are your thoughts on the website?")
        
        if result == 1:
            print("✅ Local embeddings working correctly!")
            print(f"   Matched: 'What are your thoughts on the website?' → Question {result}")
            return True
        else:
            print(f"❌ Unexpected result: {result}")
            return False
            
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

async def test_openai_embeddings():
    """Test OpenAI embeddings if API key is available."""
    print("\n2️⃣  Testing OPENAI embeddings (new)")
    print("-" * 50)
    
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("⏭️  Skipped - No OPENAI_API_KEY in .env.local")
        print("   To test OpenAI, add your key to .env.local:")
        print("   OPENAI_API_KEY=sk-proj-...")
        return None
    
    # Set OpenAI provider
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    
    # Clear module cache
    for module in ['src.embedding_semantic_matcher_universal', 'src.embeddings.factory']:
        if module in sys.modules:
            del sys.modules[module]
    
    try:
        from analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
        
        questions = [
            {'question': 'Que pensez-vous du site Web?', 'order': 0},  # French
            {'question': 'Any features that stood out?', 'order': 1},
        ]
        
        # Test cross-language matching
        matcher = UniversalSemanticQuestionMatcher(
            questions,
            similarity_threshold=0.65,
            language_code='en',  # English speaker
            questions_language_code='fr'  # French questions
        )
        
        await matcher.initialize()
        print(f"✅ Connected to OpenAI API")
        print(f"   Provider: {matcher.provider.get_provider_name()}")
        
        # Test matching
        result = await matcher.find_question_in_speech_async("What do you think of the website?")
        
        if result == 1:
            print(f"✅ Cross-language matching works!")
            print(f"   English speech → French question {result}")
            
            # Show cost estimate
            if hasattr(matcher.provider, 'total_tokens'):
                tokens = matcher.provider.total_tokens
                cost = tokens * 0.00002 / 1000
                print(f"   Tokens used: {tokens}")
                print(f"   Cost: ${cost:.8f}")
            
            return True
        else:
            print(f"⚠️  Unexpected result: {result}")
            print("   This might be due to threshold tuning needed")
            return False
            
        await matcher.close()
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_local_agent():
    """Test the local agent wrapper."""
    print("\n3️⃣  Testing LOCAL AGENT wrapper")
    print("-" * 50)
    
    try:
        # Check if agent_local.py exists
        if not os.path.exists("agent_local.py"):
            print("❌ agent_local.py not found")
            return False
        
        # Test import
        import agent_local
        print("✅ Local agent wrapper loads successfully")
        
        # Check run script
        if os.path.exists("run_local.sh"):
            print("✅ run_local.sh script available")
            print("\n   To run the local agent:")
            print("   ./run_local.sh                  # Flexible mode")
            print("   ./run_local.sh --strict         # Local only mode")
            print("   ./run_local.sh --embeddings local  # Force local embeddings")
        
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

async def main():
    print("\n🧪 SIMPLE SYSTEM TEST")
    print("=" * 60)
    print("Testing the OpenAI embeddings integration...")
    
    results = []
    
    # Test 1: Local embeddings
    result = await test_local_embeddings()
    results.append(("Local Embeddings", result))
    
    # Test 2: OpenAI embeddings
    result = await test_openai_embeddings()
    results.append(("OpenAI Embeddings", result))
    
    # Test 3: Local agent
    result = await test_local_agent()
    results.append(("Local Agent", result))
    
    # Summary
    print("\n" + "=" * 60)
    print("📋 TEST SUMMARY")
    print("=" * 60)
    
    for name, result in results:
        if result is True:
            print(f"✅ {name}: PASSED")
        elif result is False:
            print(f"❌ {name}: FAILED")
        else:
            print(f"⏭️  {name}: SKIPPED")
    
    # Instructions
    print("\n" + "=" * 60)
    print("📝 NEXT STEPS TO TEST")
    print("=" * 60)
    
    print("\n1. Test with your EXISTING setup (local embeddings):")
    print("   export EMBEDDING_PROVIDER=local")
    print("   python3 agent.py")
    
    print("\n2. Test with OPENAI embeddings:")
    print("   # Add to .env.local:")
    print("   OPENAI_API_KEY=sk-proj-...")
    print("   EMBEDDING_PROVIDER=openai")
    print("   # Then run:")
    print("   python3 agent.py")
    
    print("\n3. Test LOCAL development mode:")
    print("   ./run_local.sh")
    print("   # Your frontend should set room metadata:")
    print("   # {\"local_agent\": true}")
    
    print("\n4. Monitor in production:")
    print("   - Check logs for: 'Using OpenAI embeddings'")
    print("   - Monitor API usage in OpenAI dashboard")
    print("   - Estimated cost: ~$0.0000005 per interview")

if __name__ == "__main__":
    asyncio.run(main())