#!/usr/bin/env python3
"""
Test the cross-language fix for German study with English participant.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_cross_language_fix():
    """Test the fix for cross-language matching."""
    
    print("\n" + "="*70)
    print("TESTING CROSS-LANGUAGE FIX")
    print("German Study Questions vs English Participant")
    print("="*70)
    
    # German questions (as they would be stored for a German study)
    german_questions = [
        {
            'question': 'Was sind Ihre ersten Gedanken zum Geschmack?',
            'order': 0
        },
        {
            'question': 'Wie würden Sie den Geschmack in einem Wort beschreiben?',
            'order': 1
        },
        {
            'question': 'Welche Verbesserungen würden Sie vorschlagen?',
            'order': 2
        }
    ]
    
    # Test with the enhanced matcher
    print("\n1. Testing with ENHANCED matcher (cross-language aware)")
    print("-" * 60)
    
    enhanced_matcher = EmbeddingSemanticQuestionMatcher(
        german_questions,
        similarity_threshold=0.65,
        language_code='en',  # Participant speaks English
        questions_language_code='de'  # Questions are in German
    )
    
    # English speeches that should match the German questions
    test_cases = [
        ("So what are your initial thoughts on the flavor?", 1),
        ("Can you describe the taste in one word please?", 2),
        ("What improvements would you suggest for this product?", 3)
    ]
    
    correct = 0
    total = len(test_cases)
    
    for speech, expected in test_cases:
        detected = enhanced_matcher.find_question_in_speech(speech)
        
        if detected == expected:
            print(f"✓ '{speech[:40]}...' -> Q{detected} (correct)")
            correct += 1
        else:
            print(f"✗ '{speech[:40]}...' -> Q{detected if detected else 'None'} (expected Q{expected})")
    
    print(f"\nAccuracy: {correct}/{total} ({correct*100/total:.0f}%)")
    
    # Compare with old matcher behavior
    print("\n2. Testing with ORIGINAL matcher (not cross-language aware)")
    print("-" * 60)
    
    from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher as OriginalMatcher
    
    original_matcher = OriginalMatcher(
        german_questions,
        similarity_threshold=0.65,
        language_code='en'  # Only participant language
    )
    
    original_correct = 0
    
    for speech, expected in test_cases:
        detected = original_matcher.find_question_in_speech(speech)
        
        if detected == expected:
            print(f"✓ '{speech[:40]}...' -> Q{detected} (correct)")
            original_correct += 1
        else:
            print(f"✗ '{speech[:40]}...' -> Q{detected if detected else 'None'} (expected Q{expected})")
    
    print(f"\nAccuracy: {original_correct}/{total} ({original_correct*100/total:.0f}%)")
    
    # Summary
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    
    if correct > original_correct:
        print(f"✓ Enhanced matcher IMPROVED accuracy: {correct}/{total} vs {original_correct}/{total}")
        print("The cross-language fix is working!")
    elif correct == original_correct and correct == total:
        print(f"✓ Both matchers achieved perfect accuracy: {total}/{total}")
        print("Cross-language matching is working well!")
    else:
        print(f"⚠ No improvement or degradation detected")
        print(f"Enhanced: {correct}/{total}, Original: {original_correct}/{total}")

def test_same_language_regression():
    """Ensure the fix doesn't break same-language matching."""
    
    print("\n" + "="*70)
    print("REGRESSION TEST: Same-Language Matching")
    print("English Study Questions vs English Participant")
    print("="*70)
    
    english_questions = [
        {
            'question': 'What are your initial thoughts on the flavor?',
            'order': 0
        },
        {
            'question': 'How would you describe the taste in one word?',
            'order': 1
        }
    ]
    
    enhanced_matcher = EmbeddingSemanticQuestionMatcher(
        english_questions,
        similarity_threshold=0.65,
        language_code='en',
        questions_language_code='en'  # Same language
    )
    
    test_cases = [
        ("So what are your initial thoughts on the flavor?", 1),
        ("Can you describe the taste in one word?", 2)
    ]
    
    correct = 0
    for speech, expected in test_cases:
        detected = enhanced_matcher.find_question_in_speech(speech)
        if detected == expected:
            print(f"✓ Matched Q{detected}")
            correct += 1
        else:
            print(f"✗ Got Q{detected}, expected Q{expected}")
    
    if correct == len(test_cases):
        print("\n✓ Same-language matching still works perfectly!")
    else:
        print(f"\n⚠ Same-language accuracy: {correct}/{len(test_cases)}")

if __name__ == "__main__":
    test_cross_language_fix()
    test_same_language_regression()