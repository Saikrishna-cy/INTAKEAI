#!/usr/bin/env python3
"""
Test script for the universal semantic matcher with multiple embedding providers.
This verifies the new system works without breaking existing functionality.
"""

import os
import sys
import asyncio
import time
from typing import List, Dict
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

pytestmark = pytest.mark.skip(
    reason="manual provider benchmark script; requires heavyweight embedding providers and optional external services"
)

# Test with different providers
def run_provider_test(provider_type: str):
    """Test with a specific provider type."""
    print(f"\n{'='*70}")
    print(f"Testing with {provider_type.upper()} provider")
    print('='*70)
    
    # Set environment variable
    os.environ["EMBEDDING_PROVIDER"] = provider_type
    
    # Import after setting env var to ensure correct provider is used
    from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
    
    # Test questions in multiple languages
    test_cases = [
        {
            "name": "English Questions",
            "questions": [
                {'question': 'What do you think of the updated website?', 'order': 0},
                {'question': 'Are there any features that stood out to you? Why?', 'order': 1},
                {'question': 'How would you rate the new website?', 'order': 2}
            ],
            "participant_lang": "en",
            "questions_lang": "en",
            "test_speeches": [
                ("Hi, I'm Convo. So, what do you think of the updated website?", 1),
                ("Are there any features that stood out to you?", 2),
                ("How would you rate the new website on a scale of 1 to 10?", 3),
                ("That's interesting, can you tell me more?", None),  # Follow-up
            ]
        },
        {
            "name": "French Questions (Same Language)",
            "questions": [
                {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
                {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
                {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
            ],
            "participant_lang": "fr",
            "questions_lang": "fr",
            "test_speeches": [
                ("Bonjour, que pensez-vous du site web mis à jour ?", 1),
                ("Y a-t-il des caractéristiques qui vous ont marqué ?", 2),
                ("Comment évalueriez-vous le nouveau site Web ?", 3),
                ("Pouvez-vous m'en dire plus ?", None),  # Follow-up
            ]
        },
        {
            "name": "Cross-Language (French Questions, English Agent)",
            "questions": [
                {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
                {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
                {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
            ],
            "participant_lang": "en",
            "questions_lang": "fr",
            "test_speeches": [
                ("What do you think of the updated website?", 1),
                ("Are there any features that stood out to you? Why?", 2),
                ("How would you rate the new website?", 3),
                ("Can you elaborate on that?", None),  # Follow-up
            ]
        }
    ]
    
    async def run_tests():
        total_tests = 0
        passed_tests = 0
        
        for test_case in test_cases:
            print(f"\n{test_case['name']}")
            print("-" * 50)
            
            # Create matcher
            try:
                matcher = UniversalSemanticQuestionMatcher(
                    questions=test_case["questions"],
                    similarity_threshold=0.65,
                    language_code=test_case["participant_lang"],
                    questions_language_code=test_case["questions_lang"]
                )
                
                # Initialize
                start_time = time.time()
                await matcher.initialize()
                init_time = time.time() - start_time
                print(f"Initialization time: {init_time:.2f}s")
                
            except Exception as e:
                print(f"❌ Failed to initialize matcher: {e}")
                if provider_type == "openai" and "API key" in str(e):
                    print("   (OpenAI API key not configured - this is expected if not set)")
                continue
            
            # Test each speech
            for speech, expected in test_case["test_speeches"]:
                total_tests += 1
                
                start_time = time.time()
                result = await matcher.find_question_in_speech_async(speech)
                match_time = (time.time() - start_time) * 1000
                
                if result == expected:
                    print(f"✅ '{speech[:50]}...' → Q{result} ({match_time:.1f}ms)")
                    passed_tests += 1
                else:
                    print(f"❌ '{speech[:50]}...' → Q{result} (expected Q{expected}) ({match_time:.1f}ms)")
                    
                    # Show debug info for failures
                    if result != expected:
                        debug = await matcher.get_debug_info_async(speech)
                        if debug.get("similarities"):
                            print(f"   Top match: Q{debug['similarities'][0]['question_num']} "
                                  f"(score: {debug['similarities'][0]['total_score']:.3f})")
            
            # Cleanup
            await matcher.close()
        
        return passed_tests, total_tests
    
    # Run async tests
    passed, total = asyncio.run(run_tests())
    
    print(f"\nResults: {passed}/{total} tests passed")
    return passed == total


def test_fallback():
    """Test the hybrid provider fallback mechanism."""
    print(f"\n{'='*70}")
    print("Testing HYBRID provider with fallback")
    print('='*70)
    
    os.environ["EMBEDDING_PROVIDER"] = "hybrid"
    
    async def test_fallback_scenario():
        from convo_backend.embeddings.factory import EmbeddingProviderFactory
        from convo_backend.embeddings.config import EmbeddingConfig
        
        # Create config for hybrid (will fallback to local if no API key)
        config = EmbeddingConfig.from_env()
        provider = EmbeddingProviderFactory.create_provider(config)
        
        await provider.initialize()
        
        # Test embedding
        texts = ["Test fallback functionality", "Another test"]
        
        try:
            start_time = time.time()
            embeddings = await provider.embed_batch(texts)
            elapsed = time.time() - start_time
            
            print(f"✅ Embedding successful via {provider.get_provider_name()} provider")
            print(f"   Generated {len(embeddings)} embeddings in {elapsed:.2f}s")
            print(f"   Embedding dimension: {len(embeddings[0])}")
            
            # Show stats if available
            if hasattr(provider, 'get_stats'):
                stats = provider.get_stats()
                print(f"   Stats: {stats}")
            
        except Exception as e:
            print(f"❌ Embedding failed: {e}")
            return False
        
        await provider.close()
        return True
    
    success = asyncio.run(test_fallback_scenario())
    return success


def compare_providers():
    """Compare performance between providers."""
    print(f"\n{'='*70}")
    print("Performance Comparison")
    print('='*70)
    
    results = {}
    
    # Test texts of varying lengths
    test_texts = [
        "Short text",
        "This is a medium length text that contains more words and context.",
        "This is a much longer text that simulates what an agent might actually say during an interview. "
        "It contains multiple sentences and provides more context for the embedding model to work with. "
        "The goal is to see how different providers handle various text lengths."
    ]
    
    async def benchmark_provider(provider_type: str):
        os.environ["EMBEDDING_PROVIDER"] = provider_type
        
        try:
            from convo_backend.embeddings.factory import EmbeddingProviderFactory
            from convo_backend.embeddings.config import EmbeddingConfig
            
            config = EmbeddingConfig.from_env()
            provider = EmbeddingProviderFactory.create_provider(config)
            
            # Initialize
            start = time.time()
            await provider.initialize()
            init_time = time.time() - start
            
            # Single embedding
            start = time.time()
            single_emb = await provider.embed_text(test_texts[0])
            single_time = time.time() - start
            
            # Batch embedding
            start = time.time()
            batch_emb = await provider.embed_batch(test_texts)
            batch_time = time.time() - start
            
            await provider.close()
            
            return {
                "init_time": init_time,
                "single_time": single_time,
                "batch_time": batch_time,
                "dimension": len(single_emb)
            }
            
        except Exception as e:
            return {"error": str(e)}
    
    for provider_type in ["local", "openai", "hybrid"]:
        print(f"\nBenchmarking {provider_type}...")
        result = asyncio.run(benchmark_provider(provider_type))
        results[provider_type] = result
        
        if "error" in result:
            print(f"  ❌ Error: {result['error']}")
        else:
            print(f"  ✅ Init: {result['init_time']:.3f}s")
            print(f"     Single embed: {result['single_time']:.3f}s")
            print(f"     Batch embed (3 texts): {result['batch_time']:.3f}s")
            print(f"     Dimension: {result['dimension']}")
    
    return results


def main():
    """Run all tests."""
    print("\n" + "="*70)
    print("UNIVERSAL SEMANTIC MATCHER TEST SUITE")
    print("="*70)
    
    all_passed = True
    
    # Test local provider (should always work)
    print("\n1. Testing LOCAL provider...")
    if not run_provider_test("local"):
        all_passed = False
        print("⚠️ Local provider tests failed")
    
    # Test OpenAI provider (may fail if API key not set)
    print("\n2. Testing OPENAI provider...")
    try:
        if not run_provider_test("openai"):
            print("⚠️ OpenAI provider tests failed (this is OK if API key not configured)")
    except Exception as e:
        print(f"⚠️ OpenAI provider not available: {e}")
    
    # Test hybrid/fallback
    print("\n3. Testing HYBRID provider...")
    if not test_fallback():
        all_passed = False
        print("⚠️ Hybrid provider tests failed")
    
    # Performance comparison
    print("\n4. Performance comparison...")
    compare_providers()
    
    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)
    
    if all_passed:
        print("✅ All core tests passed!")
        print("\nThe universal matcher is working correctly and is backward compatible.")
        print("You can now safely use it with any provider by setting EMBEDDING_PROVIDER env var:")
        print("  - EMBEDDING_PROVIDER=local (default, uses existing sentence-transformer)")
        print("  - EMBEDDING_PROVIDER=openai (requires OPENAI_API_KEY)")
        print("  - EMBEDDING_PROVIDER=hybrid (uses OpenAI with local fallback)")
    else:
        print("❌ Some tests failed. Please review the output above.")
    
    print("\nNext steps:")
    print("1. Set OPENAI_API_KEY environment variable if using OpenAI")
    print("2. Update matcher_singleton.py to use UniversalSemanticQuestionMatcher")
    print("3. Test in staging environment")
    print("4. Monitor costs and performance")


if __name__ == "__main__":
    main()
