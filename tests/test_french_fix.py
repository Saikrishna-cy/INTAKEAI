#!/usr/bin/env python3
"""
Test that French same-language matching now works with lowered threshold.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Preload model to avoid timeout
from analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model
print("Preloading model...")
preload_model()

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_french_fix():
    """Test that French questions are now detected with lower threshold."""
    
    print("\nTesting French Question Detection After Fix")
    print("="*70)
    
    # French questions
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create matcher for French agent speaking French
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,  # Base threshold (will be overridden to 0.45)
        language_code='fr',  # French agent
        questions_language_code='fr'  # French questions
    )
    
    print(f"Configured thresholds:")
    print(f"  Similarity threshold: {matcher.similarity_threshold}")
    print(f"  Gap delta: {matcher.gap_delta}")
    print(f"  Is cross-language: {matcher._is_cross_language}")
    
    # Test with French agent speeches
    test_cases = [
        ("Bonjour, je m'appelle Convo. Pour commencer, que pensez-vous du site web mis à jour ?", 1),
        ("Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?", 2),
        ("Comment évalueriez-vous le nouveau site Web ?", 3),
    ]
    
    print("\nTesting French agent speeches:")
    print("-"*70)
    
    passed = 0
    for speech, expected in test_cases:
        result = matcher.find_question_in_speech(speech)
        status = "✅" if result == expected else "❌"
        
        debug = matcher.get_debug_info(speech)
        best_score = debug['similarities'][0]['total_score']
        
        print(f"\n{status} Speech: \"{speech[:60]}...\"")
        print(f"   Expected: Q{expected}, Got: Q{result if result else 'None'}")
        print(f"   Best score: {best_score:.3f} (threshold: {matcher.similarity_threshold})")
        
        if result == expected:
            passed += 1
    
    print("\n" + "="*70)
    print(f"RESULTS: {passed}/{len(test_cases)} tests passed")
    
    if passed == len(test_cases):
        print("✅ French same-language matching is now working!")
    else:
        print("❌ Still having issues with French matching")
        print("\nRecommendation: May need to lower QUESTION_MATCHER_THRESHOLD_NON_EN further")

if __name__ == "__main__":
    test_french_fix()