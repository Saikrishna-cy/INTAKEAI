#!/usr/bin/env python3
"""
Test script for semantic question matching
"""

from analyze.semantic_matching.semantic_matcher import SemanticQuestionMatcher

# Sample questions from the database
questions = [
    {
        'question': 'What are your initial thoughts on the flavor of hamburger 123?',
        'order': 0
    },
    {
        'question': 'How would you describe the taste of hamburger 123 in one word?',
        'order': 1
    },
    {
        'question': 'Which flavor component do you enjoy the most - the patty, the toppings, or the sauce?',
        'order': 2
    },
    {
        'question': 'Are there any flavors you would suggest adding or removing?',
        'order': 3
    },
    {
        'question': 'How does hamburger 123 compare to other hamburgers you have tried?',
        'order': 4
    }
]

# Test agent speeches
test_speeches = [
    # Q1 - Initial thoughts
    ("Hi, my name is Convo. So, to start off, what are your initial thoughts on the flavor of hamburger 123?", 1),
    ("Thanks for sharing! Let me ask you about your first impressions of hamburger 123's flavor.", 1),
    
    # Follow-ups (should not be detected as new questions)
    ("Great to hear that! Could you tell me a bit more about what specifically you liked?", None),
    ("Thanks for sharing that! What made it stand out?", None),
    ("Interesting! Tell me more about that.", None),
    
    # Q2 - One word
    ("Now, if you had to describe the taste of hamburger 123 in just one word, what would it be?", 2),
    ("Could you sum up the overall taste in a single word?", 2),
    
    # Q3 - Component preference
    ("Which flavor component do you enjoy the most - the patty, the toppings, or the sauce?", 3),
    ("What did you like most: was it the patty, the sauce, or the toppings?", 3),
    ("What would you say was the most enjoyable part of the hamburger for you—the patty, the toppings, or the sauce?", 3),
    
    # Q4 - Suggestions
    ("Are there any flavors you would suggest adding or removing?", 4),
    ("What changes would you suggest to the flavor profile?", 4),
    
    # Q5 - Comparison
    ("How does hamburger 123 compare to other hamburgers you have tried?", 5),
    ("Compared to other burgers you've had, how does this one stack up?", 5),
]

# Run tests
def test_semantic_matching():
    matcher = SemanticQuestionMatcher(questions, similarity_threshold=0.5)
    
    print("Testing Semantic Question Matching")
    print("=" * 50)
    
    correct = 0
    total = 0
    
    for speech, expected in test_speeches:
        detected = matcher.find_question_in_speech(speech)
        is_follow_up = matcher.is_follow_up_question(speech)
        
        # Check if detection is correct
        is_correct = detected == expected
        if is_correct:
            correct += 1
        total += 1
        
        # Print results
        status = "✓" if is_correct else "✗"
        print(f"\n{status} Speech: {speech[:60]}...")
        print(f"  Expected: Q{expected if expected else 'None (follow-up)'}")
        print(f"  Detected: Q{detected if detected else 'None'}")
        print(f"  Is follow-up: {is_follow_up}")
        
        if not is_correct:
            print(f"  ERROR: Mismatch!")
    
    print("\n" + "=" * 50)
    print(f"Results: {correct}/{total} correct ({correct*100/total:.1f}%)")
    
    return correct == total

if __name__ == "__main__":
    success = test_semantic_matching()
    exit(0 if success else 1)