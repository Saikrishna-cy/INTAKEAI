#!/usr/bin/env python3
"""
Test to confirm the German study / English participant bug.
This simulates exactly what happens in production.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

import pytest
from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher
from sentence_transformers import SentenceTransformer
import numpy as np

_SKIP_REASON = (
    "Diagnostic-only tests that load a real ~400 MB SentenceTransformer model. "
    "They use print() not assert and were written to investigate the DE/EN "
    "cross-language matching bug — not for automated CI. "
    "Running them under pytest --timeout crashes Python 3.14 because "
    "transformers' threaded tensor materialisation accesses freed memory when "
    "the timeout kills the main thread mid-load (Windows access violation)."
)

@pytest.mark.skip(reason=_SKIP_REASON)
def test_production_scenario():
    """Test the exact scenario: German study questions, English participant."""
    
    print("\n" + "="*70)
    print("TESTING PRODUCTION BUG SCENARIO")
    print("German Study Questions vs English Participant Speech")
    print("="*70)
    
    # German questions (as stored in database for German study)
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
    
    # Create matcher with German questions (simulating German study)
    print("\n1. Creating matcher with German questions (study language: DE)")
    matcher = EmbeddingSemanticQuestionMatcher(
        german_questions,
        similarity_threshold=0.65,
        language_code='de'  # Study is in German
    )
    
    # English participant speaks (what they would say in English)
    english_speeches = [
        "So what are your initial thoughts on the flavor?",
        "Can you describe the taste in one word?", 
        "What improvements would you suggest for this product?"
    ]
    
    print("\n2. Testing English participant speech against German questions:")
    print("-" * 60)
    
    for i, speech in enumerate(english_speeches):
        print(f"\nEnglish speech: '{speech}'")
        print(f"Should match German Q{i}: '{german_questions[i]['question']}'")
        
        # Try to find the question
        detected = matcher.find_question_in_speech(speech)
        
        if detected:
            print(f"✗ DETECTED: Q{detected} (Expected Q{i+1})")
        else:
            print(f"✗ NO MATCH FOUND (Expected Q{i+1})")
            
    print("\n" + "="*70)
    print("CONFIRMING THE BUG")
    print("="*70)
    print("As expected, English speech cannot match German questions.")
    print("Even though the model is multilingual, the embeddings are")
    print("created separately for each language and don't match across languages.")
    
@pytest.mark.skip(reason=_SKIP_REASON)
def test_direct_model_comparison():
    """Test the model directly to understand the embedding behavior."""
    
    print("\n" + "="*70)
    print("DIRECT MODEL EMBEDDING ANALYSIS")
    print("="*70)
    
    model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
    
    # Same semantic content in different languages
    german = "Was sind Ihre ersten Gedanken zum Geschmack?"
    english = "What are your initial thoughts on the flavor?"
    
    # Get embeddings
    german_emb = model.encode(german)
    english_emb = model.encode(english)
    
    # Calculate similarity
    similarity = np.dot(german_emb, english_emb) / (np.linalg.norm(german_emb) * np.linalg.norm(english_emb))
    
    print(f"\nGerman: '{german}'")
    print(f"English: '{english}'")
    print(f"Cosine similarity: {similarity:.4f}")
    
    if similarity > 0.8:
        print("✓ Model CAN match across languages (high similarity)")
        print("\nThe problem is NOT the model itself!")
        print("The issue must be in how we're using it or the thresholds.")
    else:
        print("✗ Model cannot match across languages effectively")

@pytest.mark.skip(reason=_SKIP_REASON)
def test_with_lower_threshold():
    """Test if lowering the threshold would help."""
    
    print("\n" + "="*70)
    print("TESTING WITH LOWER THRESHOLDS")
    print("="*70)
    
    german_questions = [
        {
            'question': 'Was sind Ihre ersten Gedanken zum Geschmack?',
            'order': 0
        }
    ]
    
    # Test with progressively lower thresholds
    thresholds = [0.65, 0.50, 0.35, 0.20, 0.10]
    
    english_speech = "What are your initial thoughts on the flavor?"
    
    for threshold in thresholds:
        matcher = EmbeddingSemanticQuestionMatcher(
            german_questions,
            similarity_threshold=threshold,
            language_code='de'
        )
        
        detected = matcher.find_question_in_speech(english_speech)
        
        if detected:
            print(f"Threshold {threshold:.2f}: ✓ MATCHED Q{detected}")
            break
        else:
            print(f"Threshold {threshold:.2f}: ✗ No match")

if __name__ == "__main__":
    test_production_scenario()
    test_direct_model_comparison()
    test_with_lower_threshold()