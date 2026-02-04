#!/usr/bin/env python3
"""
Simplified cross-language test to diagnose why German questions don't match English speech.
"""

from sentence_transformers import SentenceTransformer
import numpy as np

def test_cross_language_matching():
    """Test if the multilingual model can match German questions with English speech."""
    
    model = SentenceTransformer('paraphrase-multilingual-MiniLM-L12-v2')
    print("Testing Cross-Language Matching: German Questions vs English Speech")
    print("=" * 70)
    
    # German questions (as they would be stored in the database)
    german_questions = [
        "Was sind Ihre ersten Gedanken zum Geschmack von Hamburger 123?",
        "Wie würden Sie den Geschmack von Hamburger 123 in einem Wort beschreiben?",
        "Welche Geschmackskomponente genießen Sie am meisten?",
        "Gibt es Aromen, die Sie hinzufügen oder entfernen würden?",
        "Wie vergleicht sich Hamburger 123 mit anderen Hamburgern?"
    ]
    
    # English participant responses (what they might say)
    english_speeches = [
        "What are your initial thoughts on the flavor of hamburger 123?",
        "Describe the taste in one word please",
        "Which flavor component do you enjoy the most?",
        "Are there any flavors you would suggest adding?",
        "How does it compare to other burgers you've tried?"
    ]
    
    print("\nDirect Translation Matching:")
    print("-" * 70)
    
    # Test direct translations
    for i, (german_q, english_s) in enumerate(zip(german_questions, english_speeches)):
        german_emb = model.encode(german_q)
        english_emb = model.encode(english_s)
        
        similarity = np.dot(german_emb, english_emb) / (
            np.linalg.norm(german_emb) * np.linalg.norm(english_emb)
        )
        
        print(f"\nQuestion {i+1}:")
        print(f"  German:  {german_q[:60]}...")
        print(f"  English: {english_s[:60]}...")
        print(f"  Similarity: {similarity:.4f}")
        
        # Check against different thresholds
        thresholds = [0.65, 0.56, 0.50, 0.40, 0.35]
        matches = [similarity >= t for t in thresholds]
        print(f"  Matches: ", end="")
        for t, m in zip(thresholds, matches):
            print(f"{t}:[{'✓' if m else '✗'}] ", end="")
        print()
    
    print("\n" + "=" * 70)
    print("Cross-Match Matrix (all German questions vs all English speeches):")
    print("-" * 70)
    
    # Create embeddings for all questions and speeches
    german_embeddings = model.encode(german_questions)
    english_embeddings = model.encode(english_speeches)
    
    # Calculate similarity matrix
    similarity_matrix = np.zeros((len(german_questions), len(english_speeches)))
    for i, g_emb in enumerate(german_embeddings):
        for j, e_emb in enumerate(english_embeddings):
            similarity_matrix[i][j] = np.dot(g_emb, e_emb) / (
                np.linalg.norm(g_emb) * np.linalg.norm(e_emb)
            )
    
    # Print matrix
    print("\n     ", end="")
    for j in range(len(english_speeches)):
        print(f"   Q{j+1}  ", end="")
    print()
    
    for i in range(len(german_questions)):
        print(f"  Q{i+1}: ", end="")
        for j in range(len(english_speeches)):
            sim = similarity_matrix[i][j]
            # Highlight diagonal (should be highest)
            if i == j:
                print(f" [{sim:.2f}]", end="")
            else:
                print(f"  {sim:.2f} ", end="")
        print()
    
    print("\n" + "=" * 70)
    print("Analysis:")
    print("-" * 70)
    
    # Find the threshold that would work
    diagonal_sims = [similarity_matrix[i][i] for i in range(len(german_questions))]
    min_diagonal = min(diagonal_sims)
    avg_diagonal = np.mean(diagonal_sims)
    
    off_diagonal_sims = []
    for i in range(len(german_questions)):
        for j in range(len(english_speeches)):
            if i != j:
                off_diagonal_sims.append(similarity_matrix[i][j])
    max_off_diagonal = max(off_diagonal_sims)
    avg_off_diagonal = np.mean(off_diagonal_sims)
    
    print(f"Diagonal (correct matches):")
    print(f"  Min: {min_diagonal:.4f}")
    print(f"  Avg: {avg_diagonal:.4f}")
    print(f"\nOff-diagonal (incorrect matches):")
    print(f"  Max: {max_off_diagonal:.4f}")
    print(f"  Avg: {avg_off_diagonal:.4f}")
    print(f"\nOptimal threshold range: {max_off_diagonal:.4f} - {min_diagonal:.4f}")
    
    # Test with real agent speech patterns
    print("\n" + "=" * 70)
    print("Real Agent Speech Patterns (English agent, German questions):")
    print("-" * 70)
    
    agent_speeches = [
        "Hi there! Let me start by asking, what are your initial thoughts on the flavor of hamburger 123?",
        "Thanks for sharing that. Now, how would you describe the taste in just one word?",
        "Interesting! Which component do you enjoy most - is it the patty, toppings, or sauce?",
        "Great feedback. Are there any flavors you'd suggest adding or removing?",
        "Finally, how does hamburger 123 compare to other burgers you've tried?"
    ]
    
    for i, speech in enumerate(agent_speeches):
        speech_emb = model.encode(speech)
        similarities = []
        
        for j, g_emb in enumerate(german_embeddings):
            sim = np.dot(g_emb, speech_emb) / (
                np.linalg.norm(g_emb) * np.linalg.norm(speech_emb)
            )
            similarities.append((j+1, sim))
        
        similarities.sort(key=lambda x: x[1], reverse=True)
        
        print(f"\nAgent Speech {i+1}: \"{speech[:50]}...\"")
        print(f"  Expected Match: Q{i+1}")
        print(f"  Top 3 Matches:")
        for q_num, sim in similarities[:3]:
            status = "✓" if q_num == i+1 else " "
            print(f"    {status} Q{q_num}: {sim:.4f}")

if __name__ == "__main__":
    test_cross_language_matching()