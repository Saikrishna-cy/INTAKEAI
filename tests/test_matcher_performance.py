#!/usr/bin/env python3
"""
Test the performance of the enhanced matcher with caching.
Verifies that model loading happens only once and subsequent calls are fast.
"""

import sys
import os
import time
import asyncio
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model
from analyze.semantic_matching.matcher_singleton import get_semantic_matcher_enhanced

def test_preload_and_cache():
    """Test model preloading and caching performance."""
    
    print("Testing Enhanced Matcher Performance with Caching")
    print("="*70)
    
    # Test questions in French
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Step 1: Preload the model
    print("\n1. Preloading model...")
    start = time.time()
    model = preload_model()
    preload_time = time.time() - start
    print(f"   Model preloaded in {preload_time:.2f} seconds")
    print(f"   Model type: {type(model).__name__}")
    
    # Step 2: Create first matcher (should use preloaded model)
    print("\n2. Creating first matcher (French study, English participant)...")
    start = time.time()
    matcher1 = get_semantic_matcher_enhanced(
        french_questions, 
        0.65, 
        participant_language='en',
        study_language='fr'
    )
    create_time1 = time.time() - start
    print(f"   First matcher created in {create_time1:.2f} seconds")
    
    # Step 3: Create same matcher again (should be cached)
    print("\n3. Creating same matcher again (should use cache)...")
    start = time.time()
    matcher2 = get_semantic_matcher_enhanced(
        french_questions, 
        0.65, 
        participant_language='en',
        study_language='fr'
    )
    create_time2 = time.time() - start
    print(f"   Second matcher created in {create_time2:.2f} seconds")
    print(f"   Same instance? {matcher1 is matcher2}")
    
    # Step 4: Create different matcher (different languages)
    print("\n4. Creating different matcher (German study, English participant)...")
    start = time.time()
    matcher3 = get_semantic_matcher_enhanced(
        french_questions,  # Same questions for comparison
        0.65, 
        participant_language='en',
        study_language='de'
    )
    create_time3 = time.time() - start
    print(f"   Third matcher created in {create_time3:.2f} seconds")
    print(f"   Same instance as first? {matcher1 is matcher3}")
    
    # Step 5: Test actual matching performance
    print("\n5. Testing matching performance...")
    test_speech = "What do you think of the updated website?"
    
    start = time.time()
    result1 = matcher1.find_question_in_speech(test_speech)
    match_time1 = time.time() - start
    
    start = time.time()
    result2 = matcher2.find_question_in_speech(test_speech)
    match_time2 = time.time() - start
    
    print(f"   First matcher match time: {match_time1*1000:.2f}ms (Q{result1})")
    print(f"   Second matcher match time: {match_time2*1000:.2f}ms (Q{result2})")
    
    # Summary
    print("\n" + "="*70)
    print("PERFORMANCE SUMMARY")
    print("="*70)
    print(f"Model preload time: {preload_time:.2f}s")
    print(f"First matcher creation: {create_time1:.2f}s")
    print(f"Cached matcher retrieval: {create_time2:.2f}s")
    print(f"Speedup from caching: {create_time1/create_time2:.1f}x")
    
    if create_time2 < 0.1:
        print("\n✅ Caching is working correctly!")
    else:
        print("\n⚠️ Caching may not be working as expected")

async def test_async_creation():
    """Test async creation pattern used in production."""
    
    print("\n\nTesting Async Creation Pattern (Production Simulation)")
    print("="*70)
    
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Simulate warmup
    print("\n1. Running warmup (async)...")
    start = time.time()
    
    async def warmup_models():
        """Simulated warmup function from agent.py"""
        def _preload_sync():
            from analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model
            preload_model()
            print("   Model preloaded successfully")
        
        await asyncio.to_thread(_preload_sync)
    
    await warmup_models()
    warmup_time = time.time() - start
    print(f"   Warmup completed in {warmup_time:.2f}s")
    
    # Simulate agent creation
    print("\n2. Creating matcher (async, as in agent.py)...")
    start = time.time()
    matcher = await asyncio.to_thread(
        get_semantic_matcher_enhanced, 
        french_questions, 
        0.65, 
        'en', 
        'fr'
    )
    create_time = time.time() - start
    print(f"   Matcher created in {create_time:.2f}s")
    
    # Simulate second agent joining
    print("\n3. Second agent joining (should use cache)...")
    start = time.time()
    matcher2 = await asyncio.to_thread(
        get_semantic_matcher_enhanced, 
        french_questions, 
        0.65, 
        'en', 
        'fr'
    )
    create_time2 = time.time() - start
    print(f"   Second matcher created in {create_time2:.2f}s")
    
    print("\n" + "="*70)
    print("ASYNC PERFORMANCE SUMMARY")
    print("="*70)
    print(f"Warmup time: {warmup_time:.2f}s")
    print(f"First agent matcher: {create_time:.2f}s")
    print(f"Second agent matcher: {create_time2:.2f}s")
    
    if create_time < 1.0 and create_time2 < 0.1:
        print("\n✅ Async pattern with caching is optimized!")
    else:
        print(f"\n⚠️ Performance may need improvement")

if __name__ == "__main__":
    # Test synchronous performance
    test_preload_and_cache()
    
    # Test async pattern (as used in production)
    asyncio.run(test_async_creation())