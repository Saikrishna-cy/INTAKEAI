#!/usr/bin/env python3
"""
Quick check to see which embedding provider is configured and active.
"""

import os
from dotenv import load_dotenv

# Load environment
load_dotenv(dotenv_path=".env.local")

print("🔍 Checking Embedding Provider Configuration")
print("=" * 50)

# Check environment
provider = os.getenv("EMBEDDING_PROVIDER", "local")
api_key = os.getenv("OPENAI_API_KEY", "")

print(f"\n📋 Current Configuration:")
print(f"   EMBEDDING_PROVIDER = {provider}")
print(f"   OPENAI_API_KEY = {'✅ Set' if api_key else '❌ Not set'}")

if provider == "openai":
    print("\n✅ OpenAI embeddings are ENABLED")
    print("   The agent will use OpenAI's API for embeddings")
    print("   Cost: ~$0.00002 per 1K tokens")
    
    if not api_key:
        print("\n⚠️  WARNING: OpenAI provider selected but no API key!")
        print("   The system will fail when trying to create embeddings")
elif provider == "local":
    print("\n📍 Local embeddings are ENABLED") 
    print("   Using sentence-transformers (no API costs)")
    print("   Model: paraphrase-multilingual-MiniLM-L12-v2")
elif provider == "hybrid":
    print("\n🔄 Hybrid mode ENABLED")
    print("   Will try OpenAI first, fallback to local on errors")
else:
    print(f"\n❓ Unknown provider: {provider}")

print("\n📊 What to look for in agent logs:")
if provider == "openai":
    print('   - "Using OpenAI embeddings - no preload needed"')
    print('   - "Creating universal matcher with provider \'openai\'"')
    print('   - "Initialized universal matcher with provider: openai"')
else:
    print('   - "Successfully preloaded enhanced semantic matcher model"')
    print('   - "Creating enhanced matcher (local)"')

print("\n💡 To change provider:")
print("   Edit .env.local and set EMBEDDING_PROVIDER to 'local' or 'openai'")
print("   Then restart the agent with: python3 agent.py dev")