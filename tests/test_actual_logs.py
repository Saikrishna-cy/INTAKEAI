#!/usr/bin/env python3
"""
Test the EXACT speech from the logs where the agent IS asking about the website.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_actual_website_questions():
    """Test exact website-related questions from logs."""
    
    print("Testing ACTUAL Agent Questions About Website from Logs")
    print("="*70)
    
    # French questions
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create matcher with production settings
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='en',
        questions_language_code='fr'
    )
    
    # EXACT speeches from logs that ARE about the website
    website_speeches_from_logs = [
        # Initial greeting + Q1
        "Hi, my name is Convo and I'm a digital researcher. I'm still learning how to have great conversations, but I appreciate your patience. So to start off, what do you think of the updated website?",
        
        # Follow-ups about the website
        "Thank you for that. Could you share a bit more about what specifically stood out to you on the website?",
        "Got it. When you say the new layout is really good, is there a certain part of the layout that you particularly like?",
        
        # Q2 variations
        "That's great feedback. Moving on to the next question—are there any features that stood out to you? Why?",
        "Thanks for sharing that. What about the interviewer feature makes it stand out to you?",
        
        # Q3 variations  
        "That's a really strong rating, thank you for that. What would it take to make it a perfect 10?",
        
        # Other website-related questions
        "Great to hear that! Could you tell me a bit more about what specifically you find user-friendly about the updated website?",
        "That's really helpful to know. When you say setting up the interviews is easier, is there something specific about the website that makes it easier?",
    ]
    
    print("\nTesting each speech:")
    print("-"*70)
    
    detected_count = 0
    
    for speech in website_speeches_from_logs:
        print(f"\nSpeech: \"{speech[:80]}...\"")
        
        detected = matcher.find_question_in_speech(speech)
        
        if detected:
            print(f"  ✓ MATCHED: Question {detected}")
            detected_count += 1
        else:
            print(f"  ✗ NO MATCH")
            
        debug_info = matcher.get_debug_info(speech)
        print(f"  Threshold: {debug_info['threshold']}")
        print(f"  Top similarities:")
        for sim in debug_info['similarities'][:3]:
            match_indicator = "→" if sim['matches_threshold'] else " "
            print(f"    {match_indicator} Q{sim['question_num']}: {sim['total_score']:.4f} - {sim['question_text'][:40]}...")
    
    print("\n" + "="*70)
    print("SUMMARY")
    print("="*70)
    print(f"Detected {detected_count}/{len(website_speeches_from_logs)} questions")
    
    if detected_count == 0:
        print("\n⚠️ NO QUESTIONS DETECTED - Threshold too high!")
        print("The agent IS asking about the website but scores are below 0.40")
        
        # Find the minimum score needed
        all_scores = []
        for speech in website_speeches_from_logs:
            debug = matcher.get_debug_info(speech)
            top_score = debug['similarities'][0]['total_score']
            all_scores.append(top_score)
        
        min_score = min(all_scores)
        avg_score = sum(all_scores) / len(all_scores)
        
        print(f"\nActual score range: {min_score:.4f} - {max(all_scores):.4f}")
        print(f"Average score: {avg_score:.4f}")
        print(f"\nRECOMMENDATION: Set CROSS_LANG_THRESHOLD={min_score - 0.02:.2f}")

if __name__ == "__main__":
    test_actual_website_questions()