#!/usr/bin/env python3
"""
Debug the cross-language matching to see actual similarity scores.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher
from sentence_transformers import SentenceTransformer, util
import torch

def test_with_debugging():
    """Test with detailed debugging output."""
    
    print("\n" + "="*70)
    print("DETAILED DEBUGGING OF CROSS-LANGUAGE MATCHING")
    print("="*70)
    
    # German questions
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
    
    # Create matcher
    matcher = EmbeddingSemanticQuestionMatcher(
        german_questions,
        similarity_threshold=0.50,  # Lower threshold for testing
        language_code='en'  # Participant language is English
    )
    
    # Test speeches
    test_cases = [
        ("What are your initial thoughts on the flavor?", 0),
        ("Can you describe the taste in one word?", 1),
        ("What improvements would you suggest?", 2)
    ]
    
    print("\nDirect similarity analysis:")
    print("-" * 60)
    
    for speech, expected_idx in test_cases:
        print(f"\nEnglish: '{speech}'")
        print(f"Expected to match Q{expected_idx}: '{german_questions[expected_idx]['question']}'")
        
        # Get the embedding for the speech
        agent_embedding = matcher.model.encode(speech, convert_to_tensor=True)
        
        # Calculate similarities with all questions
        similarities = util.pytorch_cos_sim(agent_embedding, matcher.question_embeddings)[0]
        
        print("\nSimilarity scores:")
        for idx, score in enumerate(similarities):
            marker = " <-- EXPECTED" if idx == expected_idx else ""
            print(f"  Q{idx}: {score.item():.4f}{marker}")
        
        # Find best match
        best_idx = torch.argmax(similarities).item()
        best_score = similarities[best_idx].item()
        
        print(f"\nBest match: Q{best_idx} with score {best_score:.4f}")
        
        # What the matcher returns (1-indexed)
        detected = matcher.find_question_in_speech(speech)
        print(f"Matcher returns: Q{detected} (1-indexed)" if detected else "Matcher returns: None")
        
        if detected and detected - 1 == expected_idx:
            print("✓ CORRECT MATCH!")
        elif detected:
            print(f"✗ WRONG MATCH (expected Q{expected_idx + 1} in 1-indexed)")
        else:
            print("✗ NO MATCH")

def test_same_language_baseline():
    """Test German questions with German speech as a baseline."""
    
    print("\n" + "="*70)
    print("BASELINE: GERMAN QUESTIONS WITH GERMAN SPEECH")
    print("="*70)
    
    german_questions = [
        {
            'question': 'Was sind Ihre ersten Gedanken zum Geschmack?',
            'order': 0
        },
        {
            'question': 'Wie würden Sie den Geschmack in einem Wort beschreiben?',
            'order': 1
        }
    ]
    
    matcher = EmbeddingSemanticQuestionMatcher(
        german_questions,
        similarity_threshold=0.65,
        language_code='de'
    )
    
    # German speech
    german_speeches = [
        "Was sind denn Ihre ersten Gedanken zum Geschmack?",
        "Können Sie den Geschmack in einem Wort beschreiben?"
    ]
    
    for i, speech in enumerate(german_speeches):
        agent_embedding = matcher.model.encode(speech, convert_to_tensor=True)
        similarities = util.pytorch_cos_sim(agent_embedding, matcher.question_embeddings)[0]
        
        print(f"\nGerman speech: '{speech}'")
        print(f"Similarity to Q0: {similarities[0].item():.4f}")
        print(f"Similarity to Q1: {similarities[1].item():.4f}")
        
        detected = matcher.find_question_in_speech(speech)
        print(f"Detected: Q{detected}" if detected else "No match")

if __name__ == "__main__":
    test_with_debugging()
    test_same_language_baseline()