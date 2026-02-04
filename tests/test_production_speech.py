#!/usr/bin/env python3
"""
Test the EXACT agent speech from production logs against French questions.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_production_speech():
    """Test exact speech from production logs."""
    
    print("Testing EXACT Production Agent Speech")
    print("="*70)
    
    # Exact French questions from production
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create matcher with production settings
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='en',  # Participant speaks English
        questions_language_code='fr'  # Questions are in French
    )
    
    # EXACT agent speeches from your production logs
    production_speeches = [
        "Hi, my name is Convo and I'm a digital researcher. I'm still learning how to hav...",
        "Thank you for that. Could you share a bit more about what specifically stood out...",
        "Got it. When you say the new layout is really good, is there a certain part of t...",
        "Thanks for that insight. What specifically makes the interview setup easier for ...",
        "That's helpful to know. Were there any steps in particular that you're glad have...",
        "Got it, having all the questions on one page makes it smoother for you. How does...",
        "That's great to hear. So, with that efficiency, do you feel more productive over...",
        "That's great feedback. Moving on to the next question—are there any features tha...",
        "Thanks for sharing that. What about the interviewer feature makes it stand out t...",
        "Got it, smoothness can really improve the experience. Could you describe a time ...",
        "I see, so during the interview process everything feels a lot smoother and more ...",
        "That's a really strong rating, thank you for that. What would it take to make it...",
        "No worries at all. If anything does come to mind later, feel free to let us know...",
    ]
    
    print("\nTesting each speech against all questions:")
    print("-"*70)
    
    for speech in production_speeches:
        print(f"\nSpeech: \"{speech[:60]}...\"")
        
        # Check if it matches any question
        detected = matcher.find_question_in_speech(speech)
        
        if detected:
            print(f"  ✓ MATCHED: Question {detected}")
        else:
            print(f"  ✗ NO MATCH")
            
        # Get debug info to see why
        debug_info = matcher.get_debug_info(speech)
        print(f"  Threshold: {debug_info['threshold']}")
        print(f"  Top similarities:")
        for sim in debug_info['similarities'][:3]:
            print(f"    Q{sim['question_num']}: {sim['total_score']:.4f} - {sim['question_text'][:30]}...")
    
    print("\n" + "="*70)
    print("ANALYSIS")
    print("="*70)
    
    # Test specific expected matches
    test_cases = [
        ("What do you think of the updated website?", 1),
        ("Are there any features that stood out to you?", 2),
        ("How would you rate the new website?", 3),
    ]
    
    print("\nTesting standard English versions:")
    for speech, expected_q in test_cases:
        detected = matcher.find_question_in_speech(speech)
        status = "✓" if detected == expected_q else "✗"
        print(f"{status} Q{expected_q}: {speech}")
        if detected != expected_q:
            debug = matcher.get_debug_info(speech)
            print(f"   Got Q{detected}, best score: {debug['similarities'][0]['total_score']:.4f}")

if __name__ == "__main__":
    test_production_speech()