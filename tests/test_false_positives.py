#!/usr/bin/env python3
"""
Test for false positives with the lowered French threshold.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import preload_model
print("Preloading model...")
preload_model()

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_false_positives():
    """Test if lowered thresholds cause false positives."""
    
    print("\nTesting for False Positives with Lowered Thresholds")
    print("="*70)
    
    # French questions
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create French matcher with new lower threshold
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='fr',
        questions_language_code='fr'
    )
    
    print(f"French threshold: {matcher.similarity_threshold}")
    print(f"Gap delta: {matcher.gap_delta}\n")
    
    # Test unrelated French sentences that should NOT match
    false_positive_tests = [
        # General conversation
        "Bonjour, comment allez-vous aujourd'hui?",
        "Merci pour votre réponse, c'est très intéressant.",
        "Pouvez-vous m'en dire plus à ce sujet?",
        "Je comprends votre point de vue.",
        
        # Follow-up questions that aren't the main questions
        "Pourquoi pensez-vous cela?",
        "Pouvez-vous donner un exemple?",
        "Qu'est-ce qui vous fait dire ça?",
        
        # Tangentially related but not the actual questions
        "Avez-vous visité notre site?",
        "Que pensez-vous de notre service?",
        "Comment trouvez-vous l'interface?",
        
        # Agent intro without question
        "Bonjour, je m'appelle Convo et je suis un chercheur numérique.",
        "Je vais vous poser quelques questions aujourd'hui.",
    ]
    
    print("Testing potential false positives:")
    print("-"*70)
    
    false_positives = []
    
    for speech in false_positive_tests:
        result = matcher.find_question_in_speech(speech)
        
        if result:
            debug = matcher.get_debug_info(speech)
            best_score = debug['similarities'][0]['total_score']
            false_positives.append((speech, result, best_score))
            print(f"❌ FALSE POSITIVE: \"{speech[:50]}...\"")
            print(f"   Incorrectly matched to Q{result} (score: {best_score:.3f})")
        else:
            debug = matcher.get_debug_info(speech)
            best_score = debug['similarities'][0]['total_score']
            print(f"✅ Correctly rejected: \"{speech[:50]}...\"")
            print(f"   Best score: {best_score:.3f} < {matcher.similarity_threshold}")
    
    # Now test English false positives (cross-language)
    print("\n" + "="*70)
    print("Testing English false positives (cross-language scenario):")
    print("-"*70)
    
    matcher_cross = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='en',
        questions_language_code='fr'
    )
    
    print(f"Cross-language threshold: {matcher_cross.similarity_threshold}\n")
    
    english_false_positive_tests = [
        "Thank you for that feedback.",
        "Can you tell me more about that?",
        "Why do you think that is?",
        "That's interesting, what else?",
        "Let me understand better.",
        "Could you elaborate on that point?",
        "What's your opinion on this?",
        "How do you feel about it?",
    ]
    
    for speech in english_false_positive_tests:
        result = matcher_cross.find_question_in_speech(speech)
        
        if result:
            debug = matcher_cross.get_debug_info(speech)
            best_score = debug['similarities'][0]['total_score']
            false_positives.append((speech, result, best_score))
            print(f"❌ FALSE POSITIVE: \"{speech[:50]}...\"")
            print(f"   Incorrectly matched to Q{result} (score: {best_score:.3f})")
        else:
            debug = matcher_cross.get_debug_info(speech)
            best_score = debug['similarities'][0]['total_score']
            print(f"✅ Correctly rejected: \"{speech[:50]}...\"")
            print(f"   Best score: {best_score:.3f} < {matcher_cross.similarity_threshold}")
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    
    if false_positives:
        print(f"⚠️ Found {len(false_positives)} false positives!")
        print("\nFalse positive details:")
        for speech, q_num, score in false_positives:
            print(f"  - \"{speech[:40]}...\" -> Q{q_num} (score: {score:.3f})")
        print("\nRECOMMENDATION:")
        print("1. Consider using the gap_delta more effectively")
        print("2. May need to fine-tune thresholds per language")
        print("3. Could add a minimum word overlap check")
    else:
        print("✅ No false positives detected with current thresholds!")
        print("\nThe thresholds appear to be well-balanced:")
        print(f"  - French same-language: {matcher.similarity_threshold}")
        print(f"  - Cross-language: {matcher_cross.similarity_threshold}")

if __name__ == "__main__":
    test_false_positives()