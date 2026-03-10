#!/usr/bin/env python3
"""
Validation test for the enhanced semantic matcher with cross-language support.
Tests the German study -> English participant scenario.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher
import json

def test_german_study_english_participant():
    """Test the specific scenario: German study with English-speaking participant."""
    
    print("="*80)
    print("TESTING: German Study with English Participant")
    print("="*80)
    
    # German study questions (as stored in database)
    german_questions = [
        {'question': 'Was sind Ihre ersten Gedanken zum Geschmack von Hamburger 123?', 'order': 0},
        {'question': 'Wie würden Sie den Geschmack von Hamburger 123 in einem Wort beschreiben?', 'order': 1},
        {'question': 'Welche Geschmackskomponente genießen Sie am meisten - das Patty, die Beläge oder die Sauce?', 'order': 2},
        {'question': 'Gibt es Aromen, die Sie hinzufügen oder entfernen würden?', 'order': 3},
        {'question': 'Wie vergleicht sich Hamburger 123 mit anderen Hamburgern, die Sie probiert haben?', 'order': 4}
    ]
    
    # Create matcher simulating German study, English participant
    print("\nInitializing matcher:")
    print("  Study language: German (de)")
    print("  Participant language: English (en)")
    
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=german_questions,
        similarity_threshold=0.65,  # Base threshold
        language_code='en',  # Participant speaks English
        questions_language_code='de'  # Questions are in German
    )
    
    # Test with English agent speeches
    test_cases = [
        ("Hi there! Let me start by asking, what are your initial thoughts on the flavor of hamburger 123?", 1),
        ("Thanks for sharing. Now, how would you describe the taste of hamburger 123 in just one word?", 2),
        ("Interesting! Which flavor component do you enjoy the most - the patty, the toppings, or the sauce?", 3),
        ("Great feedback. Are there any flavors you would suggest adding or removing?", 4),
        ("Finally, how does hamburger 123 compare to other hamburgers you've tried?", 5),
        # Follow-ups that shouldn't match
        ("Can you tell me more about that?", None),
        ("Why do you think that is?", None),
        ("That's interesting, could you elaborate?", None),
    ]
    
    print("\n" + "-"*80)
    print("Testing Question Detection:")
    print("-"*80)
    
    correct = 0
    total = 0
    
    for speech, expected in test_cases:
        detected = matcher.find_question_in_speech(speech)
        is_correct = detected == expected
        
        if is_correct:
            correct += 1
        total += 1
        
        status = "✓" if is_correct else "✗"
        print(f"\n{status} Speech: \"{speech[:60]}...\"")
        print(f"  Expected: Q{expected if expected else 'None (follow-up)'}")
        print(f"  Detected: Q{detected if detected else 'None'}")
        
        if not is_correct:
            # Get debug info for failed matches
            debug_info = matcher.get_debug_info(speech)
            print(f"  DEBUG: Top match was Q{debug_info['similarities'][0]['question_num']} " +
                  f"with score {debug_info['similarities'][0]['total_score']:.3f}")
            print(f"  Threshold: {debug_info['threshold']:.3f}, Gap delta: {debug_info['gap_delta']:.3f}")
            print(f"  Recommendation: {debug_info['recommendation']}")
    
    print("\n" + "="*80)
    print(f"RESULTS: {correct}/{total} correct ({correct*100/total:.1f}%)")
    
    if correct == total:
        print("✓ All tests passed! Cross-language matching is working correctly.")
    else:
        print("✗ Some tests failed. Check debug output above.")
    
    print("="*80)
    
    # Test debugging functionality
    print("\n" + "="*80)
    print("DEBUGGING EXAMPLE:")
    print("="*80)
    
    test_speech = "What are your thoughts on the taste?"
    print(f"\nDebug info for: \"{test_speech}\"")
    debug = matcher.get_debug_info(test_speech)
    
    print(f"\nConfiguration:")
    print(f"  Participant language: {debug['participant_language']}")
    print(f"  Questions language: {debug['questions_language']}")
    print(f"  Cross-language mode: {debug['is_cross_language']}")
    print(f"  Similarity threshold: {debug['threshold']}")
    print(f"  Gap delta: {debug['gap_delta']}")
    
    print(f"\nTop 3 matches:")
    for i, sim in enumerate(debug['similarities'][:3], 1):
        print(f"  {i}. Q{sim['question_num']}: {sim['total_score']:.4f} " +
              f"({'MATCH' if sim['matches_threshold'] else 'no match'})")
        print(f"     Question: {sim['question_text']}")
    
    print(f"\nRecommendation: {debug['recommendation']}")
    
    return correct == total

def test_same_language_still_works():
    """Ensure same-language matching still works correctly."""
    
    print("\n" + "="*80)
    print("TESTING: Same-Language Matching (English)")
    print("="*80)
    
    english_questions = [
        {'question': 'What are your initial thoughts on the flavor of hamburger 123?', 'order': 0},
        {'question': 'How would you describe the taste in one word?', 'order': 1},
    ]
    
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=english_questions,
        similarity_threshold=0.65,
        language_code='en',
        questions_language_code='en'
    )
    
    test_cases = [
        ("So, what are your initial thoughts on the flavor of hamburger 123?", 1),
        ("Can you describe the taste in just one word?", 2),
    ]
    
    all_correct = True
    for speech, expected in test_cases:
        detected = matcher.find_question_in_speech(speech)
        is_correct = detected == expected
        status = "✓" if is_correct else "✗"
        print(f"{status} Q{expected} detected: {detected == expected}")
        if not is_correct:
            all_correct = False
    
    return all_correct

if __name__ == "__main__":
    # Run both test suites
    cross_lang_ok = test_german_study_english_participant()
    same_lang_ok = test_same_language_still_works()
    
    print("\n" + "="*80)
    print("FINAL RESULTS:")
    print("="*80)
    print(f"Cross-language matching: {'✓ PASSED' if cross_lang_ok else '✗ FAILED'}")
    print(f"Same-language matching: {'✓ PASSED' if same_lang_ok else '✗ FAILED'}")
    
    if cross_lang_ok and same_lang_ok:
        print("\n✓ All validation tests passed!")
        print("\nThe fix successfully handles:")
        print("  - German questions with English participants")
        print("  - Lower thresholds for cross-language matching (0.40)")
        print("  - Preserved same-language matching accuracy")
        print("\nTo deploy this fix:")
        print("  1. The enhanced matcher is already being used in agent.py")
        print("  2. Set CROSS_LANG_THRESHOLD=0.35 in production if needed")
        print("  3. Monitor with the new debug_info method")
    else:
        print("\n✗ Some tests failed. Review the output above.")
        exit(1)