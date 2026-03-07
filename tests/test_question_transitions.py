#!/usr/bin/env python3
"""
Test script to verify that questions with transitional phrases are correctly detected.
This tests the fix for the issue where questions with "Thanks for clarifying!" or "Got it"
were not being marked as started.
"""

from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher
import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("test")

# Test questions (hamburger study) — safe at module level (pure data, no model loading)
questions = [
    {'question': 'What are your initial thoughts on the flavor of hamburger 123?', 'order': 1},
    {'question': 'How would you describe the taste of hamburger 123 in one word?', 'order': 2},
    {'question': 'Which flavor component do you enjoy the most - the patty, the toppings, or the sauce?', 'order': 3},
    {'question': 'Are there any flavors you would suggest adding or removing?', 'order': 4},
    {'question': 'How does hamburger 123 compare to other hamburgers you have tried?', 'order': 5}
]

# Test cases — safe at module level (pure data)
test_cases = [
    # Q2 with transition - was failing
    ("Thanks for clarifying! So it sounds like the sauce had a nice balance. Now, how would you describe the taste of hamburger 123 in just one word?", 2, "Q2 with 'Thanks for clarifying!'"),

    # Q4 with transition - was failing
    ("Got it, the sauce really stood out for you. Now, are there any flavors that you would suggest adding or maybe even removing?", 4, "Q4 with 'Got it'"),

    # Q5 with transition - was failing
    ("Got it, that bigger kick would add excitement. Now, how does hamburger 123 compare to other hamburgers you've tried before?", 5, "Q5 with 'Got it'"),

    # True follow-ups that should NOT be detected as main questions
    ("That's interesting! Can you tell me more about that?", None, "Follow-up: Tell me more"),
    ("Oh really? What specifically made you feel that way?", None, "Follow-up: What specifically"),
    ("Could you elaborate on what you mean by that?", None, "Follow-up: Elaborate"),

    # Clean questions without transitions (should always work)
    ("What are your initial thoughts on the flavor of hamburger 123?", 1, "Q1 clean"),
    ("Which component did you enjoy the most - the patty, the toppings, or the sauce?", 3, "Q3 clean"),
]


def test_question_transitions():
    """Verify that questions with transitional phrases are correctly detected."""
    matcher = EmbeddingSemanticQuestionMatcher(questions, similarity_threshold=0.65)

    print("=" * 80)
    print("Testing Question Detection with Transitional Phrases")
    print("=" * 80)

    passed = 0
    failed = 0

    for speech, expected_q, description in test_cases:
        print(f"\nTest: {description}")
        print(f"Speech: {speech[:80]}...")

        detected_question = matcher.find_question_in_speech(speech)
        is_follow_up = False if detected_question else matcher.is_follow_up_question(speech)
        would_mark_as_started = bool(detected_question)

        print(f"  Detected question: Q{detected_question if detected_question else 'None'}")
        print(f"  Is follow-up: {is_follow_up}")
        print(f"  Would mark as started: {would_mark_as_started}")

        if expected_q is None:
            if detected_question is None and is_follow_up:
                print("  PASS - Correctly identified as follow-up")
                passed += 1
            else:
                print(f"  FAIL - Should be follow-up, but detected Q{detected_question}")
                failed += 1
        else:
            if detected_question == expected_q and would_mark_as_started:
                print(f"  PASS - Question Q{expected_q} would be marked as started")
                passed += 1
            else:
                print(f"  FAIL - Expected Q{expected_q}, got Q{detected_question}, would_start={would_mark_as_started}")
                failed += 1

    print("\n" + "=" * 80)
    print(f"Results: {passed}/{passed + failed} tests passed")
    assert failed == 0, f"{failed} transition detection tests failed"


def test_similarity_scores():
    """Verify similarity score structure for speeches with transitional phrases."""
    matcher = EmbeddingSemanticQuestionMatcher(questions, similarity_threshold=0.65)

    problematic_speeches = [
        "Thanks for clarifying! Now, how would you describe the taste in one word?",
        "Got it, the sauce stood out. Now, are there any flavors to add or remove?",
        "Got it, that bigger kick. Now, how does it compare to other hamburgers?"
    ]

    print("\n" + "=" * 80)
    print("Similarity Scores for Problematic Cases:")
    print("=" * 80)

    for speech in problematic_speeches:
        print(f"\n{speech[:60]}...")
        scores = matcher.get_similarity_scores(speech)[:3]
        for q_num, score in scores:
            print(f"  Q{q_num}: {score:.3f}")

    # Just verify the method returns results without error
    assert len(scores) > 0


if __name__ == "__main__":
    test_question_transitions()
    test_similarity_scores()
