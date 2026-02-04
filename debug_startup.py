#!/usr/bin/env python3
"""
Diagnostic script to identify startup delays in the agent.
"""

import asyncio
import time
import os
from datetime import datetime

async def test_warmup():
    """Test the warmup_models function to see how long it takes."""
    print(f"\n🚀 Testing Agent Startup Performance")
    print("=" * 50)
    
    # Set environment for OpenAI
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    
    print(f"\n📊 Environment:")
    print(f"  EMBEDDING_PROVIDER: {os.getenv('EMBEDDING_PROVIDER', 'not set')}")
    print(f"  OPENAI_API_KEY: {'✓ Set' if os.getenv('OPENAI_API_KEY') else '✗ Not set'}")
    
    # Test warmup_models
    print(f"\n⏱️  Testing warmup_models()...")
    start = time.time()
    
    try:
        from agent import warmup_models
        await warmup_models()
        warmup_time = time.time() - start
        print(f"  ✓ Warmup completed in {warmup_time:.2f} seconds")
    except Exception as e:
        print(f"  ✗ Warmup failed: {e}")
        warmup_time = time.time() - start
        print(f"  Time before error: {warmup_time:.2f} seconds")
    
    # Test semantic matcher initialization
    print(f"\n⏱️  Testing semantic matcher initialization...")
    start = time.time()
    
    try:
        from agent import get_semantic_matcher_enhanced_async
        
        test_questions = [
            "What is your name?",
            "How old are you?",
            "Where do you live?"
        ]
        
        matcher = await get_semantic_matcher_enhanced_async(
            test_questions, 
            0.65, 
            "en", 
            "en"
        )
        matcher_time = time.time() - start
        print(f"  ✓ Matcher initialized in {matcher_time:.2f} seconds")
        print(f"  Matcher type: {type(matcher).__name__}")
        
        # Test a match
        print(f"\n⏱️  Testing actual matching...")
        start = time.time()
        result = await matcher.find_best_match_async("What's your name?")
        match_time = time.time() - start
        print(f"  ✓ Match completed in {match_time:.3f} seconds")
        if result:
            print(f"  Match found: Question {result['index']+1}, Score: {result['score']:.3f}")
        
    except Exception as e:
        print(f"  ✗ Matcher initialization failed: {e}")
        import traceback
        traceback.print_exc()
    
    # Test OpenAI API connectivity
    print(f"\n⏱️  Testing OpenAI API connectivity...")
    start = time.time()
    
    try:
        from src.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
        provider = OpenAIEmbeddingProvider()
        
        test_text = "Hello, this is a test"
        embedding = await provider.embed_text_async(test_text)
        api_time = time.time() - start
        print(f"  ✓ OpenAI API responded in {api_time:.3f} seconds")
        print(f"  Embedding dimension: {len(embedding)}")
        
    except Exception as e:
        print(f"  ✗ OpenAI API test failed: {e}")
    
    print(f"\n📈 Summary:")
    print(f"  Total diagnostic time: {time.time():.2f} seconds")
    print(f"\n💡 Recommendations:")
    
    if warmup_time > 5:
        print(f"  ⚠️  Warmup is slow ({warmup_time:.2f}s). Check model loading.")
    else:
        print(f"  ✓ Warmup time is acceptable")
    
    if 'matcher_time' in locals() and matcher_time > 2:
        print(f"  ⚠️  Matcher initialization is slow ({matcher_time:.2f}s)")
    
    if 'api_time' in locals() and api_time > 1:
        print(f"  ⚠️  OpenAI API is slow ({api_time:.2f}s). Check network.")
    
    print("\n✅ Diagnostic complete!")

if __name__ == "__main__":
    # Check for .env.local
    if os.path.exists('.env.local'):
        from dotenv import load_dotenv
        load_dotenv('.env.local')
        print("📦 Loaded .env.local")
    
    asyncio.run(test_warmup())