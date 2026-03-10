#!/usr/bin/env python3
"""
Test why French questions are not being detected.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher

def test_french_matching():
    """Test French question matching with actual agent speech."""
    
    print("Testing French Question Detection Issue")
    print("="*70)
    
    # Exact French questions from production
    french_questions = [
        {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
        {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
        {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
    ]
    
    # Create matcher with cross-language support (French questions, French agent speech)
    print("\nTest 1: French agent speaking French (same language)")
    matcher_fr = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='fr',  # Agent speaks French
        questions_language_code='fr'  # Questions in French
    )
    
    # Test with actual French agent speech from your logs
    french_agent_speeches = [
        "Bonjour, je m'appelle Convo. Je suis un chercheur numérique et j'apprends encore à mener de bonnes conversations avec les humains. Si vous avez besoin de réfléchir un peu, n'hésitez pas à me demander de faire une pause. Pour commencer, que pensez-vous du site web mis à jour ?",
        "Bonjour, je m'appelle Convo et je suis une chercheuse numérique. Je suis encore en train d'apprendre comment avoir de bonnes conversations avec des humains. Si vous avez besoin de temps pour réfléchir, n'hésitez pas à me dire de faire une pause. Pour commencer, que pensez-vous du site web mis à jour ?",
    ]
    
    for speech in french_agent_speeches:
        print(f"\nAgent speech (French): \"{speech[:80]}...\"")
        result = matcher_fr.find_question_in_speech(speech)
        print(f"Detected: Q{result}" if result else "NO MATCH")
        
        debug = matcher_fr.get_debug_info(speech)
        print(f"Best score: {debug['similarities'][0]['total_score']:.3f} (threshold: {debug['threshold']})")
        print(f"Top 3 matches:")
        for sim in debug['similarities'][:3]:
            print(f"  Q{sim['question_num']}: {sim['total_score']:.3f}")
    
    # Now test cross-language (English participant, French questions)
    print("\n" + "="*70)
    print("\nTest 2: English agent speaking about French questions (cross-language)")
    matcher_cross = EmbeddingSemanticQuestionMatcher(
        questions=french_questions,
        similarity_threshold=0.65,
        language_code='en',  # Agent speaks English
        questions_language_code='fr'  # Questions in French
    )
    
    english_agent_speeches = [
        "Hi, my name is Convo and I'm a digital researcher. I'm still learning how to have great conversations, but I appreciate your patience. So to start off, what do you think of the updated website?",
        "That's great feedback. Moving on to the next question—are there any features that stood out to you? Why?",
        "How would you rate the new website?",
    ]
    
    for i, speech in enumerate(english_agent_speeches, 1):
        print(f"\nAgent speech (English): \"{speech[:80]}...\"")
        result = matcher_cross.find_question_in_speech(speech)
        print(f"Detected: Q{result}" if result else "NO MATCH")
        print(f"Expected: Q{i}")
        
        debug = matcher_cross.get_debug_info(speech)
        print(f"Best score: {debug['similarities'][0]['total_score']:.3f} (threshold: {debug['threshold']})")
    
    print("\n" + "="*70)
    print("ANALYSIS")
    print("="*70)
    print("""
    If French->French matching is failing, the issue is likely:
    1. The agent is not asking the questions directly
    2. The threshold is too high for French
    3. The questions are embedded in too much context
    
    If English->French cross-language is failing, the issue is:
    1. The cross-language threshold (0.40) is still too high
    2. The gap delta is preventing matches
    """)

if __name__ == "__main__":
    test_french_matching()