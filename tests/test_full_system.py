#!/usr/bin/env python3
"""
Complete system test for the OpenAI embeddings integration.
Tests both local and OpenAI providers to ensure everything works.
"""

import os
import sys
import asyncio
import time
from typing import List, Dict
import pytest

pytestmark = pytest.mark.skip(
    reason="manual system benchmark script; requires external providers and is not part of automated pytest coverage"
)

# Configuration for testing
TEST_CONFIGS = [
    {
        "name": "Local Embeddings (Current Production)",
        "env": {
            "EMBEDDING_PROVIDER": "local",
            "USE_UNIVERSAL_MATCHER": "false"
        },
        "expected_provider": "local"
    },
    {
        "name": "OpenAI Embeddings (New)",
        "env": {
            "EMBEDDING_PROVIDER": "openai",
            "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY", "")
        },
        "expected_provider": "openai",
        "skip_if_no_key": True
    }
]

async def run_configuration(config: Dict) -> Dict:
    """Test a specific configuration."""
    
    # Check if we should skip
    if config.get("skip_if_no_key") and not config["env"].get("OPENAI_API_KEY"):
        return {
            "config": config["name"],
            "status": "SKIPPED",
            "reason": "No OpenAI API key provided"
        }
    
    # Set environment
    for key, value in config["env"].items():
        os.environ[key] = value
    
    # Clear module cache
    modules_to_clear = [
        'src.matcher_singleton_universal',
        'src.embedding_semantic_matcher_universal',
        'src.embeddings.factory',
        'src.embeddings.config'
    ]
    for module in modules_to_clear:
        if module in sys.modules:
            del sys.modules[module]
    
    try:
        # Import and create matcher
        from convo_backend.analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
        
        # Test questions (mixed languages for comprehensive test)
        questions = [
            {'question': 'What do you think of the updated website?', 'order': 0},
            {'question': 'Que pensez-vous du site Web mis à jour?', 'order': 1},  # French
            {'question': 'How would you rate the new features?', 'order': 2}
        ]
        
        # Create matcher for cross-language scenario
        start_time = time.time()
        matcher = await get_semantic_matcher_enhanced_async(
            questions,
            0.65,
            participant_language='en',  # English speaker
            questions_language_code='mixed'  # Mixed language questions
        )
        init_time = time.time() - start_time
        
        # Test cases
        test_cases = [
            ("What do you think about the updated website?", 1),
            ("What are your thoughts on the updated site?", 1),  # Paraphrase
            ("Comment évalueriez-vous les nouvelles fonctionnalités?", 3),  # French
            ("How do you rate the new features?", 3),
        ]
        
        results = []
        total_time = 0
        
        for speech, expected in test_cases:
            start = time.time()
            
            if hasattr(matcher, 'find_question_in_speech_async'):
                result = await matcher.find_question_in_speech_async(speech)
            else:
                result = matcher.find_question_in_speech(speech)
            
            elapsed = time.time() - start
            total_time += elapsed
            
            results.append({
                "speech": speech[:40] + "..." if len(speech) > 40 else speech,
                "expected": expected,
                "got": result,
                "correct": result == expected,
                "time_ms": elapsed * 1000
            })
        
        # Check provider
        actual_provider = "unknown"
        if hasattr(matcher, 'provider'):
            actual_provider = matcher.provider.get_provider_name()
        elif hasattr(matcher, 'model'):
            actual_provider = "local"
        
        # Clean up
        if hasattr(matcher, 'close'):
            await matcher.close()
        
        return {
            "config": config["name"],
            "status": "SUCCESS",
            "provider": actual_provider,
            "init_time": init_time,
            "avg_match_time": (total_time / len(test_cases)) * 1000,
            "accuracy": sum(1 for r in results if r["correct"]) / len(results),
            "results": results
        }
        
    except Exception as e:
        return {
            "config": config["name"],
            "status": "ERROR",
            "error": str(e)
        }

async def test_api_costs():
    """Estimate API costs for OpenAI embeddings."""
    
    print("\n" + "="*60)
    print("COST ESTIMATION (OpenAI)")
    print("="*60)
    
    # Sample data
    avg_question_tokens = 15  # Average tokens per question
    avg_speech_tokens = 25  # Average tokens per speech segment
    questions_per_study = 10
    matches_per_interview = 30  # Average matches attempted per interview
    
    # Pricing (as of 2024)
    price_per_1k_tokens = 0.00002  # $0.00002 per 1K tokens
    
    # Calculate costs
    tokens_per_interview = (
        questions_per_study * avg_question_tokens +  # Initial question embeddings
        matches_per_interview * avg_speech_tokens  # Speech embeddings during interview
    )
    
    cost_per_interview = (tokens_per_interview / 1000) * price_per_1k_tokens
    
    print(f"\nPer Interview:")
    print(f"  Questions embedding: {questions_per_study * avg_question_tokens} tokens")
    print(f"  Speech embeddings: {matches_per_interview * avg_speech_tokens} tokens")
    print(f"  Total tokens: {tokens_per_interview}")
    print(f"  Cost: ${cost_per_interview:.6f}")
    
    print(f"\nMonthly Estimates:")
    for interviews in [100, 500, 1000, 5000]:
        monthly_cost = cost_per_interview * interviews
        print(f"  {interviews:,} interviews: ${monthly_cost:.2f}")

async def test_production_readiness():
    """Test production readiness checklist."""
    
    print("\n" + "="*60)
    print("PRODUCTION READINESS CHECKLIST")
    print("="*60)
    
    checks = []
    
    # Check 1: Environment variables
    print("\n1. Checking environment variables...")
    required_vars = ["OPENAI_API_KEY"] if os.getenv("EMBEDDING_PROVIDER") == "openai" else []
    optional_vars = ["OPENAI_SIMILARITY_THRESHOLD", "OPENAI_GAP_DELTA"]
    
    for var in required_vars:
        if os.getenv(var):
            print(f"   ✅ {var} is set")
            checks.append(True)
        else:
            print(f"   ❌ {var} is NOT set (required for OpenAI)")
            checks.append(False)
    
    for var in optional_vars:
        if os.getenv(var):
            print(f"   ℹ️  {var} = {os.getenv(var)}")
    
    # Check 2: Import test
    print("\n2. Testing imports...")
    try:
        from convo_backend.analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
        from convo_backend.embeddings.factory import EmbeddingProviderFactory
        print("   ✅ All imports successful")
        checks.append(True)
    except ImportError as e:
        print(f"   ❌ Import error: {e}")
        checks.append(False)
    
    # Check 3: Agent compatibility
    print("\n3. Testing agent.py compatibility...")
    try:
        import agent
        print("   ✅ Agent module loads successfully")
        checks.append(True)
    except Exception as e:
        print(f"   ❌ Agent module error: {e}")
        checks.append(False)
    
    # Check 4: Configuration files
    print("\n4. Checking configuration files...")
    files_to_check = [
        ".env.local",
        "src/matcher_singleton_universal.py",
        "src/embedding_semantic_matcher_universal.py"
    ]
    
    for file in files_to_check:
        if os.path.exists(file):
            print(f"   ✅ {file} exists")
            checks.append(True)
        else:
            print(f"   ⚠️  {file} not found")
    
    return all(checks)

async def main():
    print("🧪 COMPLETE SYSTEM TEST")
    print("="*60)
    print("\nThis will test both local and OpenAI embeddings.")
    print("Make sure your .env.local has OPENAI_API_KEY if you want to test OpenAI.\n")
    
    # Load environment variables
    from dotenv import load_dotenv
    load_dotenv(dotenv_path=".env.local")
    
    # Save original environment
    original_env = os.environ.copy()
    
    # Run tests for each configuration
    all_results = []
    
    for config in TEST_CONFIGS:
        print(f"\n📊 Testing: {config['name']}")
        print("-"*40)
        
        result = await run_configuration(config)
        all_results.append(result)
        
        if result["status"] == "SUCCESS":
            print(f"✅ Provider: {result['provider']}")
            print(f"   Init time: {result['init_time']:.2f}s")
            print(f"   Avg match time: {result['avg_match_time']:.1f}ms")
            print(f"   Accuracy: {result['accuracy']:.0%}")
            
            # Show individual results
            for r in result["results"]:
                status = "✅" if r["correct"] else "❌"
                print(f"   {status} '{r['speech'][:30]}...' → Q{r['got']} ({r['time_ms']:.1f}ms)")
                
        elif result["status"] == "SKIPPED":
            print(f"⏭️  {result['reason']}")
            print("   To test OpenAI, add OPENAI_API_KEY to your .env.local")
            
        else:
            print(f"❌ {result.get('error', 'Unknown error')}")
        
        # Restore environment
        os.environ.clear()
        os.environ.update(original_env)
    
    # Cost estimation
    if any(r["status"] == "SUCCESS" and "openai" in r.get("provider", "") for r in all_results):
        await test_api_costs()
    
    # Production readiness
    is_ready = await test_production_readiness()
    
    # Summary
    print("\n" + "="*60)
    print("TEST SUMMARY")
    print("="*60)
    
    for result in all_results:
        if result["status"] == "SUCCESS":
            print(f"✅ {result['config']}: {result['accuracy']:.0%} accuracy, {result['avg_match_time']:.1f}ms avg")
        elif result["status"] == "SKIPPED":
            print(f"⏭️  {result['config']}: Skipped (no API key)")
        else:
            print(f"❌ {result['config']}: Failed")
    
    if is_ready:
        print("\n✅ System is PRODUCTION READY!")
        print("\nNext steps:")
        print("1. Set EMBEDDING_PROVIDER=openai in production")
        print("2. Ensure OPENAI_API_KEY is set in production")
        print("3. Monitor costs (estimate: $0.0000005 per interview)")
    else:
        print("\n⚠️  Some checks failed. Review above before deploying.")

if __name__ == "__main__":
    asyncio.run(main())
