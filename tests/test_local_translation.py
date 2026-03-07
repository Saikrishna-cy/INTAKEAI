"""
Local test script for the translation system.
This simulates what the database trigger would do when a study is created.
"""

import asyncio
import json
import os
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables
load_dotenv('.env.local')

from collect.translation.background_translator import BackgroundTranslationService

import pytest

@pytest.mark.skip(reason="Requires real Supabase credentials (.env.local)")
async def test_translation_locally():
    """Test the translation service locally without database trigger."""
    
    # Create a test study (replace with your actual study ID)
    test_study = {
        'id': 'f67eefb9-b99c-446a-ba1d-99c92ea3b48a',  # Real study ID
        'language': 'en',  # Source language
        'name': 'Test Study'
    }
    
    print(f"🧪 Testing translation for study: {test_study['id']}")
    print(f"📝 Study language: {test_study['language']}")
    
    # Initialize the translation service
    service = BackgroundTranslationService()
    
    # Test translating to a few languages (including English!)
    target_languages = ['en', 'fr', 'es', 'zh']  # English, French, Spanish, Chinese
    
    print(f"🌍 Translating to: {target_languages}")
    
    # Run the translation
    try:
        stats = await service.translate_study_questions(
            study_id=test_study['id'],
            study_language=test_study['language'],
            target_languages=target_languages
        )
        
        print("\n✅ Translation Results:")
        for lang, count in stats.items():
            if count >= 0:
                print(f"  - {lang}: {count} questions translated")
            else:
                print(f"  - {lang}: ❌ Failed")
                
    except Exception as e:
        print(f"❌ Error: {e}")

@pytest.mark.skip(reason="Requires real Supabase credentials (.env.local)")
async def test_api_endpoint_locally():
    """Test the API endpoint locally."""
    from api_translation import app
    from fastapi.testclient import TestClient
    
    client = TestClient(app)
    
    # Test the translation endpoint
    response = client.post(
        "/api/translate-study",
        json={
            "study_id": "f67eefb9-b99c-446a-ba1d-99c92ea3b48a",
            "study_language": "en",
            "study_name": "Test Study",
            "created_at": datetime.now().isoformat()
        }
    )
    
    print(f"\n📡 API Response:")
    print(f"Status: {response.status_code}")
    print(f"Body: {json.dumps(response.json(), indent=2)}")

if __name__ == "__main__":
    print("=" * 50)
    print("🔬 LOCAL TRANSLATION SYSTEM TEST")
    print("=" * 50)
    
    # Test the translation service directly
    print("\n1️⃣ Testing Translation Service Directly:")
    asyncio.run(test_translation_locally())
    
    # Test the API endpoint
    print("\n2️⃣ Testing API Endpoint:")
    asyncio.run(test_api_endpoint_locally())