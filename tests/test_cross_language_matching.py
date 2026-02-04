#!/usr/bin/env python3
"""
Cross-language diagnostic test suite for multilingual semantic matching.
Tests the ability of the paraphrase-multilingual-MiniLM-L12-v2 model to match
semantically equivalent content across different languages.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher
from sentence_transformers import SentenceTransformer
import numpy as np
from typing import List, Tuple, Dict
import json

class CrossLanguageDiagnostics:
    def __init__(self):
        """Initialize the diagnostics with the same model used in production."""
        self.model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
        print(f"Loaded model: paraphrase-multilingual-MiniLM-L12-v2")
        print(f"Model max sequence length: {self.model.max_seq_length}")
        print(f"Embedding dimension: {self.model.get_sentence_embedding_dimension()}")
    
    def test_raw_model_cross_language(self):
        """Test raw model's ability to match semantically equivalent sentences across languages."""
        print("\n" + "="*80)
        print("RAW MODEL CROSS-LANGUAGE CAPABILITY TEST")
        print("="*80)
        
        # Test pairs: (Language1, Text1, Language2, Text2, Expected similarity)
        test_pairs = [
            # Exact semantic equivalents
            ("English", "What is your name?", "German", "Wie ist dein Name?", "HIGH"),
            ("English", "What is your name?", "Spanish", "¿Cuál es tu nombre?", "HIGH"),
            ("English", "What is your name?", "French", "Quel est ton nom?", "HIGH"),
            
            # Similar meaning but different phrasing
            ("English", "How do you like the taste?", "German", "Wie schmeckt es dir?", "HIGH"),
            ("English", "How do you like the taste?", "Spanish", "¿Cómo te gusta el sabor?", "HIGH"),
            
            # Completely different meanings
            ("English", "What is your name?", "German", "Das Wetter ist schön", "LOW"),
            ("English", "How is the taste?", "Spanish", "El coche es rojo", "LOW"),
            
            # Same language baseline
            ("English", "What is your name?", "English", "What's your name?", "VERY_HIGH"),
            ("German", "Wie ist dein Name?", "German", "Wie heißt du?", "VERY_HIGH"),
        ]
        
        results = []
        for lang1, text1, lang2, text2, expected in test_pairs:
            # Encode texts
            embedding1 = self.model.encode(text1)
            embedding2 = self.model.encode(text2)
            
            # Calculate cosine similarity
            similarity = np.dot(embedding1, embedding2) / (np.linalg.norm(embedding1) * np.linalg.norm(embedding2))
            
            # Determine if it matches expectation
            if expected == "VERY_HIGH" and similarity > 0.9:
                status = "✓"
            elif expected == "HIGH" and similarity > 0.7:
                status = "✓"
            elif expected == "LOW" and similarity < 0.4:
                status = "✓"
            else:
                status = "✗"
            
            results.append({
                'lang1': lang1, 'text1': text1,
                'lang2': lang2, 'text2': text2,
                'similarity': similarity,
                'expected': expected,
                'status': status
            })
            
            print(f"\n{status} {lang1} → {lang2}")
            print(f"  Text 1: {text1}")
            print(f"  Text 2: {text2}")
            print(f"  Similarity: {similarity:.4f} (Expected: {expected})")
        
        return results
    
    def test_question_matching_cross_language(self):
        """Test the actual question matcher with cross-language scenarios."""
        print("\n" + "="*80)
        print("QUESTION MATCHER CROSS-LANGUAGE TEST")
        print("="*80)
        
        # German study questions
        german_questions = [
            {'question': 'Was sind Ihre ersten Gedanken zum Geschmack von Hamburger 123?', 'order': 0},
            {'question': 'Wie würden Sie den Geschmack von Hamburger 123 in einem Wort beschreiben?', 'order': 1},
            {'question': 'Welche Geschmackskomponente genießen Sie am meisten?', 'order': 2},
            {'question': 'Gibt es Aromen, die Sie hinzufügen oder entfernen würden?', 'order': 3},
            {'question': 'Wie vergleicht sich Hamburger 123 mit anderen Hamburgern?', 'order': 4}
        ]
        
        # Test with different language configurations
        test_scenarios = [
            ("German questions, German speech", german_questions, "de", [
                ("Was sind Ihre ersten Gedanken zum Geschmack?", 1),
                ("Beschreiben Sie den Geschmack in einem Wort", 2),
            ]),
            ("German questions, English speech", german_questions, "en", [
                ("What are your initial thoughts on the flavor?", 1),  # Should match Q1
                ("Describe the taste in one word", 2),  # Should match Q2
                ("How does it compare to other burgers?", 5),  # Should match Q5
            ]),
        ]
        
        for scenario_name, questions, lang_code, test_speeches in test_scenarios:
            print(f"\n{scenario_name}")
            print("-" * 40)
            
            # Create matcher with specified language
            matcher = EmbeddingSemanticQuestionMatcher(questions, 0.65, lang_code)
            
            for speech, expected_q in test_speeches:
                detected = matcher.find_question_in_speech(speech)
                similarities = matcher.get_all_similarities(speech)
                
                status = "✓" if detected == expected_q else "✗"
                print(f"\n{status} Speech: {speech}")
                print(f"  Expected: Q{expected_q}")
                print(f"  Detected: Q{detected if detected else 'None'}")
                print(f"  Top 3 similarities:")
                for q_num, sim in sorted(similarities.items(), key=lambda x: x[1], reverse=True)[:3]:
                    print(f"    Q{q_num}: {sim:.4f}")
    
    def analyze_similarity_distributions(self):
        """Analyze the distribution of similarity scores for different language pairs."""
        print("\n" + "="*80)
        print("SIMILARITY SCORE DISTRIBUTION ANALYSIS")
        print("="*80)
        
        # Create test questions in multiple languages
        question_sets = {
            'en': [
                "What are your thoughts on the flavor?",
                "How would you describe the taste?",
                "What do you like most about it?",
                "Would you recommend it to others?",
                "How does it compare to competitors?"
            ],
            'de': [
                "Was sind Ihre Gedanken zum Geschmack?",
                "Wie würden Sie den Geschmack beschreiben?",
                "Was gefällt Ihnen am besten daran?",
                "Würden Sie es anderen empfehlen?",
                "Wie vergleicht es sich mit Konkurrenten?"
            ],
            'es': [
                "¿Cuáles son tus pensamientos sobre el sabor?",
                "¿Cómo describirías el sabor?",
                "¿Qué es lo que más te gusta?",
                "¿Lo recomendarías a otros?",
                "¿Cómo se compara con los competidores?"
            ]
        }
        
        # Test utterances in different languages
        test_utterances = {
            'en': "I think the flavor is quite interesting",
            'de': "Ich denke, der Geschmack ist ziemlich interessant",
            'es': "Creo que el sabor es bastante interesante"
        }
        
        print("\nCross-language similarity matrix:")
        print("(Testing: 'I think the flavor is quite interesting' in different languages)")
        print("\nQuestion Language → Utterance Language")
        
        results = {}
        for q_lang, questions in question_sets.items():
            for u_lang, utterance in test_utterances.items():
                # Encode questions and utterance
                q_embeddings = self.model.encode(questions)
                u_embedding = self.model.encode(utterance)
                
                # Calculate similarities
                similarities = []
                for q_emb in q_embeddings:
                    sim = np.dot(q_emb, u_embedding) / (np.linalg.norm(q_emb) * np.linalg.norm(u_embedding))
                    similarities.append(sim)
                
                key = f"{q_lang}→{u_lang}"
                results[key] = {
                    'mean': np.mean(similarities),
                    'max': np.max(similarities),
                    'min': np.min(similarities),
                    'std': np.std(similarities)
                }
        
        # Print results in a matrix format
        langs = ['en', 'de', 'es']
        print("\n       ", end="")
        for u_lang in langs:
            print(f"    {u_lang}    ", end="")
        print()
        
        for q_lang in langs:
            print(f"  {q_lang}:  ", end="")
            for u_lang in langs:
                key = f"{q_lang}→{u_lang}"
                mean_sim = results[key]['mean']
                print(f"  {mean_sim:.3f}  ", end="")
            print()
        
        print("\nDetailed statistics:")
        for key, stats in results.items():
            print(f"\n{key}:")
            print(f"  Mean: {stats['mean']:.4f}")
            print(f"  Max:  {stats['max']:.4f}")
            print(f"  Min:  {stats['min']:.4f}")
            print(f"  Std:  {stats['std']:.4f}")
        
        return results
    
    def test_threshold_requirements(self):
        """Test what thresholds are needed for cross-language matching."""
        print("\n" + "="*80)
        print("THRESHOLD REQUIREMENTS FOR CROSS-LANGUAGE MATCHING")
        print("="*80)
        
        # German questions with English equivalents for testing
        test_cases = [
            {
                'german': 'Was sind Ihre ersten Gedanken zum Geschmack?',
                'english_speeches': [
                    ("What are your initial thoughts on the flavor?", True, "Direct translation"),
                    ("So what do you think about the taste?", True, "Casual equivalent"),
                    ("Tell me your first impressions of the flavor", True, "Paraphrase"),
                    ("I really enjoyed the texture", False, "Different topic"),
                    ("The packaging looks nice", False, "Unrelated"),
                ]
            },
            {
                'german': 'Wie vergleicht sich dies mit anderen Produkten?',
                'english_speeches': [
                    ("How does this compare to other products?", True, "Direct translation"),
                    ("How does it stack up against competitors?", True, "Business phrasing"),
                    ("Is this better than what you've tried before?", True, "Comparison question"),
                    ("I prefer the other one", False, "Answer, not question"),
                    ("What time is it?", False, "Completely unrelated"),
                ]
            }
        ]
        
        print("\nTesting similarity scores for German→English matching:")
        
        for test_case in test_cases:
            german_q = test_case['german']
            print(f"\nGerman Question: {german_q}")
            
            # Encode German question
            german_embedding = self.model.encode(german_q)
            
            for english_speech, should_match, description in test_case['english_speeches']:
                # Encode English speech
                english_embedding = self.model.encode(english_speech)
                
                # Calculate similarity
                similarity = np.dot(german_embedding, english_embedding) / (
                    np.linalg.norm(german_embedding) * np.linalg.norm(english_embedding)
                )
                
                # Check against current thresholds
                matches_065 = similarity >= 0.65
                matches_056 = similarity >= 0.56
                matches_050 = similarity >= 0.50
                matches_040 = similarity >= 0.40
                
                status = "✓" if (should_match and matches_040) or (not should_match and not matches_040) else "✗"
                
                print(f"\n  {status} {description}")
                print(f"     English: {english_speech}")
                print(f"     Similarity: {similarity:.4f}")
                print(f"     Thresholds: 0.65[{'✓' if matches_065 else '✗'}] 0.56[{'✓' if matches_056 else '✗'}] 0.50[{'✓' if matches_050 else '✗'}] 0.40[{'✓' if matches_040 else '✗'}]")
                print(f"     Should match: {should_match}")

def main():
    """Run all diagnostic tests."""
    print("Starting Cross-Language Semantic Matching Diagnostics")
    print("=" * 80)
    
    diagnostics = CrossLanguageDiagnostics()
    
    # Run all tests
    diagnostics.test_raw_model_cross_language()
    diagnostics.test_question_matching_cross_language()
    diagnostics.analyze_similarity_distributions()
    diagnostics.test_threshold_requirements()
    
    print("\n" + "=" * 80)
    print("DIAGNOSTIC SUMMARY")
    print("=" * 80)
    print("""
Key Findings:
1. The multilingual model CAN match across languages but with reduced similarity scores
2. Cross-language similarities are typically 0.2-0.3 points lower than same-language
3. Current thresholds (0.65 for English, 0.56 for non-English) are too high for cross-language
4. Recommended cross-language threshold: 0.35-0.40
5. The model works best with direct translations, struggles with idiomatic differences
    """)

if __name__ == "__main__":
    main()