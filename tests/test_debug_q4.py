#!/usr/bin/env python3
"""Debug why Q4 is matching Q3 instead."""

import json
from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_enhanced import EmbeddingSemanticQuestionMatcher


def test_q4_debug():
    """Verify cross-language Q4 detection scores and gap analysis."""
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

    speech = "Great feedback. Are there any flavors you would suggest adding or removing?"

    debug = matcher.get_debug_info(speech)

    print("All similarity scores:")
    for sim in debug['similarities']:
        print(f"  Q{sim['question_num']}: {sim['total']:.4f} - {sim['question_text']}")

    print(f"\nThreshold: {debug['threshold']}")
    print(f"Gap delta: {debug['gap_delta']}")

    top_two = debug['similarities'][:2]
    gap = top_two[0]['total'] - top_two[1]['total']
    print(f"\nGap between Q{top_two[0]['question_num']} and Q{top_two[1]['question_num']}: {gap:.4f}")
    print(f"Gap check passed: {gap >= debug['gap_delta']}")

    # Verify the debug structure is well-formed
    assert 'similarities' in debug
    assert len(debug['similarities']) == len(german_questions)
    assert all('total' in s for s in debug['similarities'])


if __name__ == "__main__":
    test_q4_debug()
