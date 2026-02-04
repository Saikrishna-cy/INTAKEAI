#!/usr/bin/env python3
"""
Test the actual French study questions against English agent speech.
This will help us determine the right threshold for French->English matching.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sentence_transformers import SentenceTransformer
import numpy as np

def test_actual_french_study():
    """Test the exact French questions from the production study."""
    
    model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
    
    print("Testing Actual French Study Questions vs English Agent Speech")
    print("="*70)
    
    # Exact French questions from the production logs
    french_questions = [
        "Que pensez-vous du site Web mis à jour ?",  # What do you think of the updated website?
        "Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?",  # Are there features that stood out? Why?
        "Comment évalueriez-vous le nouveau site Web ?"  # How would you rate the new website?
    ]
    
    # Typical English agent speeches for these questions (from logs)
    english_agent_speeches = [
        # For Q1 - "What do you think of the updated website?"
        [
            "Hi, my name is Convo. What do you think of the updated website?",
            "So, what are your thoughts on the updated website?",
            "I'd love to hear what you think about the updated website.",
            "Tell me, what's your opinion on the updated website?",
            "What are your thoughts on the updated site?",
        ],
        # For Q2 - "Are there features that stood out? Why?"
        [
            "Are there any features that stood out to you? Why?",
            "Were there any features that caught your attention? What made them stand out?",
            "Any features that particularly stood out? I'd love to know why.",
            "What features stood out to you and why?",
            "Moving on, are there any features that stood out to you? Why?",
        ],
        # For Q3 - "How would you rate the new website?"
        [
            "How would you rate the new website?",
            "Finally, how would you rate the new website?",
            "On a scale of 1 to 10, how would you rate the new website?",
            "What rating would you give the new website?",
            "How would you evaluate the new website?",
        ]
    ]
    
    print("\nCalculating similarity scores for each question:")
    print("-"*70)
    
    all_scores = []
    
    for q_idx, (french_q, english_speeches) in enumerate(zip(french_questions, english_agent_speeches), 1):
        print(f"\nQuestion {q_idx}: {french_q}")
        print("="*50)
        
        french_emb = model.encode(french_q)
        
        scores_for_question = []
        for english_speech in english_speeches:
            english_emb = model.encode(english_speech)
            similarity = np.dot(french_emb, english_emb) / (
                np.linalg.norm(french_emb) * np.linalg.norm(english_emb)
            )
            scores_for_question.append(similarity)
            all_scores.append(similarity)
            
            # Check against different thresholds
            status_040 = "✓" if similarity >= 0.40 else "✗"
            status_035 = "✓" if similarity >= 0.35 else "✗"
            status_030 = "✓" if similarity >= 0.30 else "✗"
            status_025 = "✓" if similarity >= 0.25 else "✗"
            
            print(f"  Speech: \"{english_speech[:50]}...\"")
            print(f"    Score: {similarity:.4f} | 0.40[{status_040}] 0.35[{status_035}] 0.30[{status_030}] 0.25[{status_025}]")
        
        avg_score = np.mean(scores_for_question)
        min_score = np.min(scores_for_question)
        max_score = np.max(scores_for_question)
        
        print(f"\n  Summary for Q{q_idx}:")
        print(f"    Average: {avg_score:.4f}")
        print(f"    Min: {min_score:.4f}")
        print(f"    Max: {max_score:.4f}")
    
    print("\n" + "="*70)
    print("OVERALL ANALYSIS")
    print("="*70)
    
    overall_avg = np.mean(all_scores)
    overall_min = np.min(all_scores)
    overall_max = np.max(all_scores)
    
    print(f"Overall similarity range: {overall_min:.4f} - {overall_max:.4f}")
    print(f"Overall average: {overall_avg:.4f}")
    
    # Recommend threshold
    recommended_threshold = overall_min - 0.05  # 5% margin below minimum
    print(f"\nRecommended threshold: {recommended_threshold:.4f}")
    print(f"Current threshold: 0.40")
    
    if recommended_threshold < 0.40:
        print(f"\n⚠️ THRESHOLD TOO HIGH!")
        print(f"Set CROSS_LANG_THRESHOLD={recommended_threshold:.2f} in production")
    else:
        print(f"\n✓ Current threshold should work")
    
    # Test cross-contamination (wrong questions matching)
    print("\n" + "="*70)
    print("CROSS-CONTAMINATION CHECK")
    print("="*70)
    print("Testing if questions incorrectly match other questions:")
    
    for q_idx, french_q in enumerate(french_questions, 1):
        french_emb = model.encode(french_q)
        print(f"\nQ{q_idx}: {french_q[:40]}...")
        
        for other_idx, other_speeches in enumerate(english_agent_speeches, 1):
            if other_idx == q_idx:
                continue  # Skip the correct match
            
            max_wrong_score = 0
            for speech in other_speeches:
                english_emb = model.encode(speech)
                similarity = np.dot(french_emb, english_emb) / (
                    np.linalg.norm(french_emb) * np.linalg.norm(english_emb)
                )
                max_wrong_score = max(max_wrong_score, similarity)
            
            print(f"  vs Q{other_idx} speeches: Max similarity = {max_wrong_score:.4f}")

if __name__ == "__main__":
    test_actual_french_study()