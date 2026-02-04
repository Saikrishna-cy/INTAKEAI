#!/usr/bin/env python3
"""
Test script for generic semantic question matching with different study types
"""

from analyze.semantic_matching.generic_semantic_matcher import GenericSemanticQuestionMatcher

# Test Case 1: Original hamburger questions
hamburger_questions = [
    {'question': 'What are your initial thoughts on the flavor of hamburger 123?', 'order': 0},
    {'question': 'How would you describe the taste of hamburger 123 in one word?', 'order': 1},
    {'question': 'Which flavor component do you enjoy the most - the patty, the toppings, or the sauce?', 'order': 2},
    {'question': 'Are there any flavors you would suggest adding or removing?', 'order': 3},
    {'question': 'How does hamburger 123 compare to other hamburgers you have tried?', 'order': 4}
]

# Test Case 2: Coffee study questions
coffee_questions = [
    {'question': 'What is your first impression of the aroma of this coffee blend?', 'order': 0},
    {'question': 'How would you rate the strength of the coffee on a scale of 1 to 10?', 'order': 1},
    {'question': 'Do you prefer this coffee black or with milk and sugar?', 'order': 2},
    {'question': 'What time of day would you most enjoy drinking this coffee?', 'order': 3},
    {'question': 'Would you recommend this coffee to a friend who enjoys medium roast?', 'order': 4}
]

# Test Case 3: App usability questions
app_questions = [
    {'question': 'What was your initial experience navigating through the app?', 'order': 0},
    {'question': 'Which feature did you find most useful and why?', 'order': 1},
    {'question': 'Did you encounter any difficulties or confusing elements?', 'order': 2},
    {'question': 'How would you improve the user interface?', 'order': 3},
    {'question': 'Would you use this app daily, weekly, or occasionally?', 'order': 4}
]

def test_study(study_name: str, questions: list, test_speeches: list):
    """Test a specific study's questions"""
    print(f"\n{'='*60}")
    print(f"Testing: {study_name}")
    print(f"{'='*60}")
    
    matcher = GenericSemanticQuestionMatcher(questions, similarity_threshold=0.45)
    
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
        speech_preview = speech[:80] + "..." if len(speech) > 80 else speech
        print(f"\n{status} Speech: {speech_preview}")
        print(f"  Expected: Q{expected if expected else 'None (follow-up)'}")
        print(f"  Detected: Q{detected if detected else 'None'}")
        print(f"  Is follow-up: {is_follow_up}")
        
        if not is_correct:
            print(f"  ERROR: Mismatch!")
    
    accuracy = correct * 100 / total if total > 0 else 0
    print(f"\nResults: {correct}/{total} correct ({accuracy:.1f}%)")
    return accuracy

# Test speeches for hamburger study
hamburger_speeches = [
    # Q1 - Initial thoughts
    ("Hi there! Let me start by asking, what are your initial thoughts on the flavor of hamburger 123?", 1),
    ("So tell me, what's your first impression of how hamburger 123 tastes?", 1),
    
    # Follow-ups
    ("That's interesting! Can you tell me more about that?", None),
    ("Oh really? What specifically made you feel that way?", None),
    
    # Q2 - One word
    ("Now, if you had to describe the taste in just one word, what would it be?", 2),
    ("Can you sum up the flavor of hamburger 123 in a single word?", 2),
    
    # Q3 - Component preference
    ("Which part did you enjoy most - was it the patty, the toppings, or the sauce?", 3),
    ("What stood out to you more: the meat patty, the sauce, or the toppings on top?", 3),
    
    # Q4 - Suggestions
    ("Are there any flavors you think we should add or remove?", 4),
    ("What changes would you suggest to improve the taste?", 4),
    
    # Q5 - Comparison
    ("How does this hamburger compare to others you've tried before?", 5),
    ("Compared to other burgers, how would you rate hamburger 123?", 5),
]

# Test speeches for coffee study
coffee_speeches = [
    # Q1 - First impression of aroma
    ("Let's begin with your first impression of the coffee's aroma.", 1),
    ("What are your initial thoughts about how this coffee blend smells?", 1),
    
    # Follow-ups
    ("Interesting! Tell me more about that.", None),
    ("What specifically about the aroma caught your attention?", None),
    
    # Q2 - Strength rating
    ("On a scale from 1 to 10, how would you rate the coffee's strength?", 2),
    ("How strong is this coffee if you had to rate it from 1 to 10?", 2),
    
    # Q3 - Preference (black or with additions)
    ("Do you prefer drinking this coffee black or would you add milk and sugar?", 3),
    ("Would you drink this black or with milk and sugar?", 3),
    
    # Q4 - Time of day
    ("What time of day would you most enjoy having this coffee?", 4),
    ("When during the day would you prefer to drink this?", 4),
    
    # Q5 - Recommendation
    ("Would you recommend this to a friend who likes medium roast coffee?", 5),
    ("If your friend enjoys medium roast, would you suggest they try this?", 5),
]

# Test speeches for app study
app_speeches = [
    # Q1 - Initial navigation experience
    ("Let's start with your initial experience navigating through the app.", 1),
    ("What was your first impression when you started using the app?", 1),
    
    # Follow-ups
    ("Can you elaborate on that experience?", None),
    ("Thanks for sharing! What else did you notice?", None),
    
    # Q2 - Most useful feature
    ("Which feature did you find most useful and can you tell me why?", 2),
    ("What was the most helpful feature in the app for you?", 2),
    
    # Q3 - Difficulties
    ("Did you encounter any difficulties or confusing elements while using it?", 3),
    ("Were there any parts that were hard to use or confusing?", 3),
    
    # Q4 - UI improvements
    ("How would you improve the user interface design?", 4),
    ("What changes would you suggest for the interface?", 4),
    
    # Q5 - Usage frequency
    ("Would you use this app daily, weekly, or just occasionally?", 5),
    ("How often do you think you'd use this app - every day, once a week, or less?", 5),
]

def main():
    """Run all tests"""
    print("\nTesting Generic Semantic Question Matcher")
    print("=" * 60)
    
    results = []
    
    # Test hamburger study
    accuracy1 = test_study("Hamburger Study", hamburger_questions, hamburger_speeches)
    results.append(("Hamburger Study", accuracy1))
    
    # Test coffee study
    accuracy2 = test_study("Coffee Study", coffee_questions, coffee_speeches)
    results.append(("Coffee Study", accuracy2))
    
    # Test app usability study
    accuracy3 = test_study("App Usability Study", app_questions, app_speeches)
    results.append(("App Study", accuracy3))
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    for study_name, accuracy in results:
        print(f"{study_name}: {accuracy:.1f}%")
    
    avg_accuracy = sum(acc for _, acc in results) / len(results)
    print(f"\nOverall Average Accuracy: {avg_accuracy:.1f}%")
    
    # Check if all studies passed threshold
    threshold = 70.0
    all_passed = all(acc >= threshold for _, acc in results)
    
    if all_passed:
        print(f"✓ All studies passed the {threshold}% accuracy threshold!")
    else:
        print(f"✗ Some studies failed the {threshold}% accuracy threshold")
        print("\nThe generic matcher may need tuning for specific study types.")
    
    return all_passed

if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)