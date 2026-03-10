#!/usr/bin/env python3
"""Debug why Q4 is matching Q3 instead."""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher
import json

# German study questions
german_questions = [
    {'question': 'Was sind Ihre ersten Gedanken zum Geschmack von Hamburger 123?', 'order': 0},
    {'question': 'Wie würden Sie den Geschmack von Hamburger 123 in einem Wort beschreiben?', 'order': 1},
    {'question': 'Welche Geschmackskomponente genießen Sie am meisten - das Patty, die Beläge oder die Sauce?', 'order': 2},
    {'question': 'Gibt es Aromen, die Sie hinzufügen oder entfernen würden?', 'order': 3},
    {'question': 'Wie vergleicht sich Hamburger 123 mit anderen Hamburgern, die Sie probiert haben?', 'order': 4}
]

matcher = EmbeddingSemanticQuestionMatcher(
    questions=german_questions,
    similarity_threshold=0.65,
    language_code='en',
    questions_language_code='de'
)

# The problematic speech
speech = "Great feedback. Are there any flavors you would suggest adding or removing?"

print("Analyzing problematic Q4 detection:")
print("="*70)
print(f"Speech: {speech}")
print()

debug = matcher.get_debug_info(speech)

print("All similarity scores:")
for sim in debug['similarities']:
    print(f"  Q{sim['question_num']}: {sim['total_score']:.4f} - {sim['question_text']}")

print(f"\nThreshold: {debug['threshold']}")
print(f"Gap delta: {debug['gap_delta']}")

# Check gap between top 2
top_two = debug['similarities'][:2]
gap = top_two[0]['total_score'] - top_two[1]['total_score']
print(f"\nGap between Q{top_two[0]['question_num']} and Q{top_two[1]['question_num']}: {gap:.4f}")
print(f"Gap requirement: {debug['gap_delta']}")
print(f"Gap check passed: {gap >= debug['gap_delta']}")

print("\nProblem: Q3 (flavor components) and Q4 (add/remove flavors) are semantically similar")
print("Both are about flavor preferences, causing confusion in cross-language matching.")