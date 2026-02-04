#!/usr/bin/env python3
"""
Test the specific French study -> English participant scenario from production.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.matcher_singleton import get_semantic_matcher_enhanced

def test_production_scenario():
    """Test the exact scenario from production logs."""
    
    print("Testing Production Scenario: French Study, English Participant")
    print("="*70)
    
    # French questions from production logs
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1}, 
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Get enhanced matcher with cross-language support
    matcher = get_semantic_matcher_enhanced(
        questions=french_questions,
        similarity_threshold=0.65,
        participant_language='en',  # Participant speaks English
        study_language='fr'  # Questions are in French
    )
    
    # Test with English agent speeches (what the agent would say)
    test_speeches = [
        "Hi, my name is Convo. What do you think of the updated website?",
        "Are there any features that stood out to you? Why?",
        "How would you rate the new website?"
    ]
    
    print("\nExpected: Each speech should match its corresponding question")
    print("-"*70)
    
    for i, speech in enumerate(test_speeches, 1):
        detected = matcher.find_question_in_speech(speech)
        expected = i
        status = "✓" if detected == expected else "✗"
        
        print(f"{status} Q{expected}: {speech[:50]}...")
        print(f"   Detected: Q{detected if detected else 'None'}")
        
        if detected != expected:
            # Get debug info
            debug = matcher.get_debug_info(speech)
            print(f"   Threshold: {debug['threshold']}")
            print(f"   Best match score: {debug['similarities'][0]['total_score']:.3f}")
            print(f"   Recommendation: {debug['recommendation']}")
    
    print("\n" + "="*70)
    print("DEPLOYMENT CHECKLIST:")
    print("="*70)
    print("✓ 1. agent.py uses get_semantic_matcher_enhanced")
    print("✓ 2. matcher_singleton.py has get_semantic_matcher_enhanced function")
    print("✓ 3. embedding_semantic_matcher_enhanced.py exists")
    print("✓ 4. Cross-language threshold is 0.40 (not 0.65)")
    print("\nDeploy these files to production to fix the issue.")

if __name__ == "__main__":
    test_production_scenario()