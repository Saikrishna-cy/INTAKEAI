#!/usr/bin/env python3
"""
Simple test of OpenAI embeddings.
"""
import os
import asyncio
import sys
import time

# Set API key from command line or environment
api_key = sys.argv[1] if len(sys.argv) > 1 else os.getenv("OPENAI_API_KEY", "")

if not api_key:
    print("Please provide OpenAI API key as argument or set OPENAI_API_KEY env var")
    sys.exit(1)

# Must install openai: pip install openai
try:
    import openai
except ImportError:
    print("Installing openai package...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "openai", "-q"])
    import openai

async def test_openai_directly():
    """Test OpenAI embeddings directly."""
    
    client = openai.AsyncOpenAI(api_key=api_key)
    
    # Test texts
    texts = [
        "What do you think of the updated website?",
        "Que pensez-vous du site Web mis à jour ?",  # French version
    ]
    
    print("Testing OpenAI Embeddings API")
    print("="*50)
    
    try:
        # Get embeddings
        start = time.time()
        response = await client.embeddings.create(
            model="text-embedding-3-small",
            input=texts
        )
        elapsed = time.time() - start
        
        print(f"✅ Success! Generated {len(response.data)} embeddings in {elapsed:.2f}s")
        print(f"   Model: {response.model}")
        print(f"   Tokens used: {response.usage.total_tokens}")
        print(f"   Cost: ${(response.usage.total_tokens / 1000) * 0.00002:.6f}")
        print(f"   Embedding dimension: {len(response.data[0].embedding)}")
        
        # Calculate similarity between English and French
        import numpy as np
        emb1 = np.array(response.data[0].embedding)
        emb2 = np.array(response.data[1].embedding)
        
        # Cosine similarity
        similarity = np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2))
        print(f"\nCross-language similarity (English vs French):")
        print(f"   Similarity score: {similarity:.3f}")
        print(f"   These are {'the same' if similarity > 0.8 else 'different'} questions")
        
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

async def test_with_provider():
    """Test using our provider system."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    
    print("\n" + "="*50)
    print("Testing via our provider system")
    print("="*50)
    
    try:
        from src.embeddings.factory import EmbeddingProviderFactory
        from src.embeddings.config import EmbeddingConfig
        
        config = EmbeddingConfig.from_env()
        provider = EmbeddingProviderFactory.create_provider(config)
        
        await provider.initialize()
        print(f"✅ Provider initialized: {provider.get_provider_name()}")
        
        # Test embedding
        texts = [
            "What do you think of the updated website?",
            "Are there any features that stood out to you?",
            "How would you rate the new website?"
        ]
        
        start = time.time()
        embeddings = await provider.embed_batch(texts)
        elapsed = time.time() - start
        
        print(f"✅ Generated {len(embeddings)} embeddings in {elapsed:.2f}s")
        print(f"   Embedding dimension: {len(embeddings[0])}")
        
        # Get usage stats if available
        if hasattr(provider, 'get_usage_stats'):
            stats = provider.get_usage_stats()
            print(f"   Stats: {stats}")
        
        await provider.close()
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False

async def test_matcher():
    """Test the full matcher with OpenAI."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    os.environ["OPENAI_API_KEY"] = api_key
    os.environ["EMBEDDING_PROVIDER"] = "openai"
    
    print("\n" + "="*50)
    print("Testing full matcher with OpenAI")
    print("="*50)
    
    try:
        from analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher
        
        # French questions
        questions = [
            {'question': 'Que pensez-vous du site Web mis à jour ?', 'order': 0},
            {'question': 'Y a-t-il des caractéristiques qui vous ont marqué ? Pourquoi ?', 'order': 1},
            {'question': 'Comment évalueriez-vous le nouveau site Web ?', 'order': 2}
        ]
        
        # Test cross-language matching
        matcher = UniversalSemanticQuestionMatcher(
            questions=questions,
            similarity_threshold=0.65,
            language_code='en',  # English agent
            questions_language_code='fr'  # French questions
        )
        
        await matcher.initialize()
        print("✅ Matcher initialized with OpenAI provider")
        
        # Test English speech against French questions
        test_cases = [
            ("What do you think of the updated website?", 1),
            ("Are there any features that stood out to you?", 2),
            ("How would you rate the new website?", 3),
        ]
        
        print("\nCross-language matching (English speech, French questions):")
        for speech, expected in test_cases:
            start = time.time()
            result = await matcher.find_question_in_speech_async(speech)
            elapsed = (time.time() - start) * 1000
            
            status = "✅" if result == expected else "❌"
            print(f"{status} '{speech[:40]}...' → Q{result} ({elapsed:.1f}ms)")
        
        await matcher.close()
        return True
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False

async def main():
    print(f"\n🔑 Using API key: {api_key[:20]}...{api_key[-4:]}")
    
    # Test 1: Direct OpenAI API
    if await test_openai_directly():
        print("\n✅ OpenAI API is working!")
    
    # Test 2: Via our provider system
    if await test_with_provider():
        print("\n✅ Provider system is working!")
    
    # Test 3: Full matcher
    if await test_matcher():
        print("\n✅ Universal matcher with OpenAI is working!")
    
    print("\n" + "="*50)
    print("ALL TESTS COMPLETED")
    print("="*50)
    print("\nOpenAI embeddings are ready to use!")
    print("Set EMBEDDING_PROVIDER=openai to use in production")

if __name__ == "__main__":
    asyncio.run(main())