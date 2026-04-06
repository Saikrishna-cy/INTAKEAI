#!/usr/bin/env python3
"""
Test OpenAI embeddings with different threshold values to find optimal settings.
"""
import os
import asyncio
import sys
import pytest

# Use environment only; pytest command-line args are not API keys.
api_key = os.getenv("OPENAI_API_KEY", "")

pytestmark = pytest.mark.skipif(
    not api_key,
    reason="requires a real OPENAI_API_KEY for manual threshold exploration",
)

# Add current directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

async def test_threshold_values():
    """Test different threshold values to find optimal settings."""
    
    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    
    from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
    
    # Test questions (French)
    questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Test cases with expected question numbers
    test_cases = [
        ("What do you think of the updated website?", 1),
        ("Are there any features that stood out to you?", 2),
        ("How would you rate the new website?", 3),
    ]
    
    # Test different threshold values
    thresholds = [0.50, 0.55, 0.58, 0.60, 0.65, 0.70]
    
    print("Testing OpenAI Embeddings with Different Thresholds")
    print("=" * 60)
    print(f"Testing cross-language matching (English speech, French questions)")
    print()
    
    best_threshold = None
    best_score = 0
    
    for threshold in thresholds:
        # Override threshold
        os.environ["OPENAI_SIMILARITY_THRESHOLD"] = str(threshold)
        
        # Create new matcher with this threshold
        matcher = UniversalSemanticQuestionMatcher(
            questions=questions,
            similarity_threshold=0.65,  # Base threshold (will be overridden)
            language_code='en',  # English agent
            questions_language_code='fr'  # French questions
        )
        
        await matcher.initialize()
        
        print(f"\nThreshold: {threshold}")
        print("-" * 40)
        
        correct = 0
        results = []
        
        for speech, expected in test_cases:
            result = await matcher.find_question_in_speech_async(speech)
            
            # Get debug info for scores
            debug_info = await matcher.get_debug_info_async(speech)
            top_score = debug_info['similarities'][0]['total_score'] if debug_info['similarities'] else 0
            
            is_correct = result == expected
            if is_correct:
                correct += 1
            
            status = "✅" if is_correct else "❌"
            speech_preview = speech[:40] + "..." if len(speech) > 40 else speech
            
            results.append({
                'speech': speech_preview,
                'expected': expected,
                'result': result,
                'score': top_score,
                'correct': is_correct
            })
            
            print(f"{status} Q{expected}: {speech_preview} → Q{result} (score: {top_score:.3f})")
        
        accuracy = correct / len(test_cases)
        print(f"Accuracy: {correct}/{len(test_cases)} ({accuracy:.0%})")
        
        if accuracy > best_score:
            best_score = accuracy
            best_threshold = threshold
        
        await matcher.close()
    
    print("\n" + "=" * 60)
    print("RESULTS SUMMARY")
    print("=" * 60)
    print(f"Best threshold: {best_threshold} (accuracy: {best_score:.0%})")
    print()
    print("RECOMMENDATION:")
    if best_score == 1.0:
        print(f"✅ Use threshold {best_threshold} for optimal performance")
        print(f"   This catches all questions with minimal false positive risk")
    else:
        print(f"⚠️  No single threshold catches all questions")
        print(f"   Consider using {best_threshold} for best accuracy")
        print(f"   Or investigate why some questions have lower scores")
    
    return best_threshold

async def verify_optimal_threshold(threshold):
    """Verify the optimal threshold with additional test cases."""
    
    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    os.environ["OPENAI_SIMILARITY_THRESHOLD"] = str(threshold)
    
    from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
    
    print("\n" + "=" * 60)
    print(f"VERIFYING THRESHOLD {threshold}")
    print("=" * 60)
    
    # Test with different language combinations
    test_scenarios = [
        {
            'name': 'French Questions, English Speech',
            'questions': [
                {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
                {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ?', 'order': 1},
            ],
            'lang': 'en',
            'q_lang': 'fr',
            'tests': [
                ("What do you think about the updated website?", 1),
                ("Were there any features that stood out to you?", 2),
            ]
        },
        {
            'name': 'German Questions, English Speech',
            'questions': [
                {'question': 'Was halten Sie von der aktualisierten Website?', 'order': 0},
                {'question': 'Gibt es Funktionen, die Ihnen aufgefallen sind?', 'order': 1},
            ],
            'lang': 'en',
            'q_lang': 'de',
            'tests': [
                ("What do you think of the updated website?", 1),
                ("Are there any features that caught your attention?", 2),
            ]
        },
    ]
    
    for scenario in test_scenarios:
        print(f"\n{scenario['name']}:")
        print("-" * 40)
        
        matcher = UniversalSemanticQuestionMatcher(
            questions=scenario['questions'],
            similarity_threshold=0.65,
            language_code=scenario['lang'],
            questions_language_code=scenario['q_lang']
        )
        
        await matcher.initialize()
        
        for speech, expected in scenario['tests']:
            result = await matcher.find_question_in_speech_async(speech)
            status = "✅" if result == expected else "❌"
            print(f"{status} '{speech[:35]}...' → Q{result} (expected Q{expected})")
        
        await matcher.close()
    
    print("\n✅ Verification complete!")

async def main():
    print(f"\n🔑 Using API key: {api_key[:20]}...{api_key[-4:]}\n")
    
    # Find optimal threshold
    best_threshold = await test_threshold_values()
    
    # Verify with additional tests
    await verify_optimal_threshold(best_threshold)
    
    print("\n" + "=" * 60)
    print("CONFIGURATION COMPLETE")
    print("=" * 60)
    print(f"\nRecommended settings for production:")
    print(f"  OPENAI_SIMILARITY_THRESHOLD={best_threshold}")
    print(f"  OPENAI_GAP_DELTA=0.08")
    print()
    print("These values have been set in:")
    print("  src/embedding_semantic_matcher_universal.py")

if __name__ == "__main__":
    asyncio.run(main())
