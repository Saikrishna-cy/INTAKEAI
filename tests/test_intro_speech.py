#!/usr/bin/env python3
"""
Test what the agent SHOULD be saying to ask the French questions in English.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_expected_agent_questions():
    """Test what the agent should be saying."""
    
    print("Testing What Agent SHOULD Say for French Questions")
    print("="*70)
    
    # French questions
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create matcher
    matcher = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='en',
        questions_language_code='fr'
    )
    
    # What the agent SHOULD be saying (direct translations)
    expected_agent_questions = [
        "What do you think of the updated website?",
        "Are there any features that stood out to you? Why?",
        "How would you rate the new website?",
    ]
    
    print("\nAgent SHOULD be asking these questions in English:")
    print("-"*70)
    
    for i, english_q in enumerate(expected_agent_questions, 1):
        print(f"\nQ{i}: {english_q}")
        detected = matcher.find_question_in_speech(english_q)
        
        if detected == i:
            print(f"  ✓ Correctly matches Q{i}")
        else:
            print(f"  ✗ ERROR: Detected as Q{detected}")
            
        debug = matcher.get_debug_info(english_q)
        print(f"  Similarity scores:")
        for sim in debug['similarities'][:3]:
            print(f"    Q{sim['question_num']}: {sim['total_score']:.4f}")
    
    print("\n" + "="*70)
    print("PROBLEM IDENTIFIED")
    print("="*70)
    print("""
The agent is NOT asking the main questions directly!
    
From the logs, the agent is saying things like:
- "Hi, my name is Convo and I'm a digital researcher..."
- "Thanks for that insight. What specifically makes..."
- "That's helpful to know. Were there any steps..."

These are follow-ups and conversation, NOT the main questions.

The agent should be asking:
- "What do you think of the updated website?"
- "Are there any features that stood out to you? Why?"
- "How would you rate the new website?"

The issue is likely that:
1. The agent prompts are not being translated from French to English
2. OR the agent is not being instructed to ask the questions directly
""")
    
    # Test with agent intro + question
    print("\nTesting agent intro + question pattern:")
    print("-"*70)
    
    intro_patterns = [
        "Hi, my name is Convo. So, what do you think of the updated website?",
        "Thanks for sharing that. Now, are there any features that stood out to you? Why?",
        "Great feedback. Finally, how would you rate the new website?",
    ]
    
    for i, speech in enumerate(intro_patterns, 1):
        print(f"\n{speech}")
        detected = matcher.find_question_in_speech(speech)
        
        if detected == i:
            print(f"  ✓ Correctly matches Q{i}")
        else:
            print(f"  ✗ Detected as Q{detected}")
            
        debug = matcher.get_debug_info(speech)
        best_score = debug['similarities'][0]['total_score']
        print(f"  Best score: {best_score:.4f} (threshold: {debug['threshold']})")

if __name__ == "__main__":
    test_expected_agent_questions()