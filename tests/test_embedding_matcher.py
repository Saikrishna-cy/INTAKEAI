#!/usr/bin/env python3
"""
Test script for embedding-based semantic question matching.
Target: 80%+ accuracy across different study types.
"""

from analyze.semantic_matching.embedding_semantic_matcher import EmbeddingSemanticQuestionMatcher
import time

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
    print(f"\n{'='*70}")
    print(f"Testing: {study_name}")
    print(f"{'='*70}")
    
    # Initialize matcher
    start_time = time.time()
    matcher = EmbeddingSemanticQuestionMatcher(questions, similarity_threshold=0.65)
    init_time = time.time() - start_time
    print(f"Initialization time: {init_time:.2f}s")
    
    correct = 0
    total = 0
    
    for speech, expected in test_speeches:
        start_time = time.time()
        detected = matcher.find_question_in_speech(speech)
        is_follow_up = matcher.is_follow_up_question(speech)
        inference_time = (time.time() - start_time) * 1000  # Convert to ms
        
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
        print(f"  Inference time: {inference_time:.1f}ms")
        
        if not is_correct:
            # Show similarity scores for debugging
            scores = matcher.get_similarity_scores(speech)[:3]
            print(f"  Top scores: {', '.join([f'Q{q}: {s:.3f}' for q, s in scores])}")
    
    accuracy = correct * 100 / total if total > 0 else 0
    print(f"\n{'='*70}")
    print(f"Results: {correct}/{total} correct ({accuracy:.1f}%)")
    return accuracy

# Extended test speeches for more comprehensive testing
hamburger_speeches = [
    # Q1 - Initial thoughts (various phrasings)
    ("Hi there! Let me start by asking, what are your initial thoughts on the flavor of hamburger 123?", 1),
    ("So tell me, what's your first impression of how hamburger 123 tastes?", 1),
    ("I'd love to hear your immediate reaction to the flavor of hamburger 123.", 1),
    ("What comes to mind when you first taste hamburger 123?", 1),
    
    # Follow-ups
    ("That's interesting! Can you tell me more about that?", None),
    ("Oh really? What specifically made you feel that way?", None),
    ("Could you elaborate on what you mean by that?", None),
    
    # Q2 - One word (various phrasings)
    ("Now, if you had to describe the taste in just one word, what would it be?", 2),
    ("Can you sum up the flavor of hamburger 123 in a single word?", 2),
    ("Give me one word that captures the taste of hamburger 123.", 2),
    ("How would you describe hamburger 123's flavor using only one word?", 2),
    
    # More follow-ups
    ("Interesting choice! Why that particular word?", None),
    ("Thanks for sharing that.", None),
    
    # Q3 - Component preference (various phrasings)
    ("Which part did you enjoy most - was it the patty, the toppings, or the sauce?", 3),
    ("What stood out to you more: the meat patty, the sauce, or the toppings on top?", 3),
    ("Between the patty, toppings, and sauce, which flavor component was your favorite?", 3),
    ("Of all the components - patty, sauce, toppings - which did you like best?", 3),
    
    # Q4 - Suggestions (various phrasings)
    ("Are there any flavors you think we should add or remove?", 4),
    ("What changes would you suggest to improve the taste?", 4),
    ("Do you have any suggestions for flavors to add or take away?", 4),
    ("How would you modify the flavors if you could?", 4),
    
    # Q5 - Comparison (various phrasings)
    ("How does this hamburger compare to others you've tried before?", 5),
    ("Compared to other burgers, how would you rate hamburger 123?", 5),
    ("In comparison to other hamburgers you've had, where does this one stand?", 5),
    ("How does hamburger 123 stack up against other burgers you've eaten?", 5),
]

coffee_speeches = [
    # Q1 - First impression of aroma
    ("Let's begin with your first impression of the coffee's aroma.", 1),
    ("What are your initial thoughts about how this coffee blend smells?", 1),
    ("Tell me your immediate reaction to the aroma of this coffee.", 1),
    ("What's your first take on the coffee's scent?", 1),
    
    # Follow-ups
    ("Interesting! Tell me more about that.", None),
    ("What specifically about the aroma caught your attention?", None),
    
    # Q2 - Strength rating
    ("On a scale from 1 to 10, how would you rate the coffee's strength?", 2),
    ("How strong is this coffee if you had to rate it from 1 to 10?", 2),
    ("Give me a number from 1 to 10 for the strength of this coffee.", 2),
    ("Rate the coffee's strength on a scale of one to ten.", 2),
    
    # Q3 - Preference (black or with additions)
    ("Do you prefer drinking this coffee black or would you add milk and sugar?", 3),
    ("Would you drink this black or with milk and sugar?", 3),
    ("How do you prefer this coffee - black or with additions like milk and sugar?", 3),
    
    # Q4 - Time of day
    ("What time of day would you most enjoy having this coffee?", 4),
    ("When during the day would you prefer to drink this?", 4),
    ("At what time of day would this coffee be perfect for you?", 4),
    
    # Q5 - Recommendation
    ("Would you recommend this to a friend who likes medium roast coffee?", 5),
    ("If your friend enjoys medium roast, would you suggest they try this?", 5),
    ("Do you think someone who likes medium roast would enjoy this coffee?", 5),
]

app_speeches = [
    # Q1 - Initial navigation experience
    ("Let's start with your initial experience navigating through the app.", 1),
    ("What was your first impression when you started using the app?", 1),
    ("Tell me about your initial experience with the app's navigation.", 1),
    ("How did you find navigating the app when you first started?", 1),
    
    # Follow-ups
    ("Can you elaborate on that experience?", None),
    ("Thanks for sharing! What else did you notice?", None),
    
    # Q2 - Most useful feature
    ("Which feature did you find most useful and can you tell me why?", 2),
    ("What was the most helpful feature in the app for you?", 2),
    ("Which app feature stood out as being the most useful to you?", 2),
    ("Tell me which feature you found most valuable and why.", 2),
    
    # Q3 - Difficulties
    ("Did you encounter any difficulties or confusing elements while using it?", 3),
    ("Were there any parts that were hard to use or confusing?", 3),
    ("Did anything in the app confuse you or cause difficulties?", 3),
    
    # Q4 - UI improvements
    ("How would you improve the user interface design?", 4),
    ("What changes would you suggest for the interface?", 4),
    ("If you could improve the UI, what would you change?", 4),
    
    # Q5 - Usage frequency
    ("Would you use this app daily, weekly, or just occasionally?", 5),
    ("How often do you think you'd use this app - every day, once a week, or less?", 5),
    ("Do you see yourself using this app daily, weekly, or occasionally?", 5),
]

def main():
    """Run all tests"""
    print("\n" + "="*70)
    print("Testing Embedding-Based Semantic Question Matcher")
    print("Target: 80%+ accuracy across all study types")
    print("="*70)
    
    results = []
    
    # Test hamburger study
    print("\n[1/3] Testing Hamburger Study...")
    accuracy1 = test_study("Hamburger Study", hamburger_questions, hamburger_speeches)
    results.append(("Hamburger Study", accuracy1))
    
    # Test coffee study
    print("\n[2/3] Testing Coffee Study...")
    accuracy2 = test_study("Coffee Study", coffee_questions, coffee_speeches)
    results.append(("Coffee Study", accuracy2))
    
    # Test app usability study
    print("\n[3/3] Testing App Usability Study...")
    accuracy3 = test_study("App Usability Study", app_questions, app_speeches)
    results.append(("App Study", accuracy3))
    
    # Summary
    print("\n" + "="*70)
    print("FINAL SUMMARY")
    print("="*70)
    for study_name, accuracy in results:
        status = "✓" if accuracy >= 80 else "✗"
        print(f"{status} {study_name}: {accuracy:.1f}%")
    
    avg_accuracy = sum(acc for _, acc in results) / len(results)
    print(f"\nOverall Average Accuracy: {avg_accuracy:.1f}%")
    
    # Check if target met
    target = 80.0
    all_passed = all(acc >= target for _, acc in results)
    
    if all_passed:
        print(f"\n🎉 SUCCESS! All studies achieved {target}%+ accuracy!")
        print("The embedding-based matcher is ready for production use.")
    else:
        failed = [name for name, acc in results if acc < target]
        print(f"\n⚠️  Some studies failed the {target}% threshold: {', '.join(failed)}")
        print("Consider adjusting the similarity threshold or adding more training examples.")
    
    return all_passed

if __name__ == "__main__":
    success = main()
    exit(0 if success else 1)