#!/usr/bin/env python3
"""
Comprehensive testing script for translation and embedding services in dev environment.
Tests the complete flow: study creation -> translation -> embedding generation -> lazy loading.
"""

import asyncio
import json
import os
import sys
import time
from datetime import datetime
from typing import Optional, Dict, List
from uuid import uuid4
import requests
from dotenv import load_dotenv
import pytest

pytest.skip(
    "manual end-to-end dev script; requires external services and optional CLI dependencies",
    allow_module_level=True,
)

from colorama import init, Fore, Style

# Initialize colorama for colored output
init()

# Load environment variables
load_dotenv('.env.local')

# Add the src directory to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from collect.translation.background_translator import BackgroundTranslationService
from storage.caching.embeddings_cache import get_or_create_question_embeddings
from supabase import create_client

class TestRunner:
    """Test runner for translation and embedding services."""

    def __init__(self):
        """Initialize test runner."""
        self.supabase = self._get_supabase_client()
        self.translation_service = BackgroundTranslationService()
        self.test_study_id = None

    def _get_supabase_client(self):
        """Get Supabase client."""
        url = os.getenv("SUPABASE_URL")
        service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        return create_client(url, service_role_key)

    def _print_header(self, text: str):
        """Print formatted header."""
        print(f"\n{Fore.CYAN}{'='*60}")
        print(f"{Fore.CYAN}🧪 {text}")
        print(f"{Fore.CYAN}{'='*60}{Style.RESET_ALL}")

    def _print_success(self, text: str):
        """Print success message."""
        print(f"{Fore.GREEN}✅ {text}{Style.RESET_ALL}")

    def _print_error(self, text: str):
        """Print error message."""
        print(f"{Fore.RED}❌ {text}{Style.RESET_ALL}")

    def _print_info(self, text: str):
        """Print info message."""
        print(f"{Fore.YELLOW}ℹ️  {text}{Style.RESET_ALL}")

    def _print_step(self, step: int, text: str):
        """Print step message."""
        print(f"\n{Fore.BLUE}Step {step}: {text}{Style.RESET_ALL}")

    async def test_1_existing_study_translation(self, study_id: str):
        """Test 1: Translation service with existing study."""
        self._print_header("TEST 1: EXISTING STUDY TRANSLATION")

        try:
            # Fetch study details
            self._print_step(1, "Fetching study details")
            study = self.supabase.table("studies").select("*").eq("id", study_id).single().execute()

            if not study.data:
                self._print_error(f"Study {study_id} not found")
                return False

            self._print_info(f"Study: {study.data.get('name', 'Unnamed')}")
            self._print_info(f"Language: {study.data.get('language', 'en')}")

            # Fetch questions
            self._print_step(2, "Fetching study questions")
            questions = self.supabase.table("studies_questions")\
                .select("*")\
                .eq("study_id", study_id)\
                .execute()

            self._print_info(f"Found {len(questions.data)} questions")

            # Test translation
            self._print_step(3, "Running translation service")
            target_languages = ['en', 'fr', 'es', 'zh']  # English, French, Spanish, Chinese

            stats = await self.translation_service.translate_study_questions(
                study_id=study_id,
                study_language=study.data.get('language', 'en'),
                target_languages=target_languages
            )

            # Print results
            self._print_step(4, "Translation Results")
            for lang, count in stats.items():
                if count >= 0:
                    self._print_success(f"{lang}: {count} questions translated")
                else:
                    self._print_error(f"{lang}: Translation failed")

            # Verify in database
            self._print_step(5, "Verifying translations in database")
            for lang in target_languages:
                translations = self.supabase.table("studies_questions_translations")\
                    .select("id")\
                    .eq("study_id", study_id)\
                    .eq("target_language", lang)\
                    .execute()

                self._print_info(f"{lang}: {len(translations.data)} translations in DB")

            return True

        except Exception as e:
            self._print_error(f"Test failed: {e}")
            return False

    async def test_2_embedding_generation(self, study_id: str):
        """Test 2: Embedding generation and caching."""
        self._print_header("TEST 2: EMBEDDING GENERATION & CACHING")

        try:
            # Fetch questions
            self._print_step(1, "Fetching study questions")
            questions = self.supabase.table("studies_questions")\
                .select("*")\
                .eq("study_id", study_id)\
                .limit(5)\
                .execute()

            if not questions.data:
                self._print_error("No questions found")
                return False

            self._print_info(f"Testing with {len(questions.data)} questions")

            # Test embedding generation for different languages
            languages_to_test = ['en', 'fr']

            for lang in languages_to_test:
                self._print_step(2, f"Generating embeddings for {lang}")

                start_time = time.time()
                embeddings, provider, model = await get_or_create_question_embeddings(
                    study_id=study_id,
                    target_language=lang,
                    questions=questions.data
                )
                elapsed = time.time() - start_time

                self._print_success(f"Generated {len(embeddings)} embeddings in {elapsed:.2f}s")
                self._print_info(f"Provider: {provider}, Model: {model}")

                # Test caching - should be faster second time
                self._print_step(3, f"Testing cache for {lang}")

                start_time = time.time()
                cached_embeddings, _, _ = await get_or_create_question_embeddings(
                    study_id=study_id,
                    target_language=lang,
                    questions=questions.data
                )
                cached_elapsed = time.time() - start_time

                self._print_success(f"Retrieved from cache in {cached_elapsed:.2f}s")

                if cached_elapsed < elapsed:
                    self._print_success("Cache is working (faster retrieval)")

                # Verify in database
                self._print_step(4, f"Verifying embeddings in database for {lang}")
                db_embeddings = self.supabase.table("studies_questions_embeddings")\
                    .select("question_id, provider, model")\
                    .eq("study_id", study_id)\
                    .eq("target_language", lang)\
                    .execute()

                self._print_info(f"Found {len(db_embeddings.data)} embeddings in DB")

            return True

        except Exception as e:
            self._print_error(f"Test failed: {e}")
            return False

    async def test_3_api_endpoint(self, study_id: str):
        """Test 3: API endpoint for translation trigger."""
        self._print_header("TEST 3: TRANSLATION API ENDPOINT")

        try:
            # Check if API server is running
            self._print_step(1, "Checking if API server is running")

            api_url = "http://localhost:8001"

            try:
                response = requests.get(f"{api_url}/health", timeout=2)
                if response.status_code == 200:
                    self._print_success("API server is running")
                else:
                    self._print_error("API server returned non-200 status")
                    self._print_info("Start the API server with: python api_translation.py")
                    return False
            except requests.exceptions.RequestException:
                self._print_error("API server is not running")
                self._print_info("Start the API server with: python api_translation.py")
                return False

            # Test translation endpoint
            self._print_step(2, "Testing translation endpoint")

            payload = {
                "study_id": study_id,
                "study_language": "en",
                "study_name": "Test Study",
                "created_at": datetime.now().isoformat(),
                "manual_trigger": True
            }

            response = requests.post(
                f"{api_url}/api/translate-study",
                json=payload
            )

            if response.status_code == 200:
                self._print_success(f"API Response: {response.json()}")
            else:
                self._print_error(f"API returned {response.status_code}: {response.text}")
                return False

            # Test status endpoint
            self._print_step(3, "Testing status endpoint")

            response = requests.get(f"{api_url}/api/translation-status/{study_id}")

            if response.status_code == 200:
                self._print_info(f"Status: {response.json()}")

            return True

        except Exception as e:
            self._print_error(f"Test failed: {e}")
            return False

    async def test_4_lazy_loading_simulation(self, study_id: str):
        """Test 4: Simulate lazy loading during interview start."""
        self._print_header("TEST 4: LAZY LOADING SIMULATION")

        try:
            self._print_step(1, "Simulating interview start without pre-computed data")

            # Delete some translations to simulate missing data
            self._print_info("Clearing some cached translations to test lazy loading")

            # Get a few question IDs
            questions = self.supabase.table("studies_questions")\
                .select("id")\
                .eq("study_id", study_id)\
                .limit(2)\
                .execute()

            if questions.data:
                question_ids = [q['id'] for q in questions.data]

                # Delete translations for these questions
                self.supabase.table("studies_questions_translations")\
                    .delete()\
                    .in_("question_id", question_ids)\
                    .eq("target_language", "fr")\
                    .execute()

                self._print_info(f"Cleared translations for {len(question_ids)} questions")

            # Simulate lazy loading
            self._print_step(2, "Triggering lazy load for French translations")

            start_time = time.time()
            stats = await self.translation_service.translate_study_questions(
                study_id=study_id,
                study_language="en",
                target_languages=["fr"]
            )
            elapsed = time.time() - start_time

            self._print_success(f"Lazy loaded {stats.get('fr', 0)} translations in {elapsed:.2f}s")

            # Clear and test embedding lazy loading
            self._print_step(3, "Testing embedding lazy loading")

            # Clear some embeddings
            if questions.data:
                self.supabase.table("studies_questions_embeddings")\
                    .delete()\
                    .in_("question_id", question_ids)\
                    .eq("target_language", "en")\
                    .execute()

                self._print_info("Cleared some embeddings")

            # Trigger lazy load
            questions_full = self.supabase.table("studies_questions")\
                .select("*")\
                .eq("study_id", study_id)\
                .limit(2)\
                .execute()

            start_time = time.time()
            embeddings, provider, model = await get_or_create_question_embeddings(
                study_id=study_id,
                target_language="en",
                questions=questions_full.data
            )
            elapsed = time.time() - start_time

            self._print_success(f"Lazy loaded {len(embeddings)} embeddings in {elapsed:.2f}s")

            return True

        except Exception as e:
            self._print_error(f"Test failed: {e}")
            return False

    async def run_all_tests(self, study_id: Optional[str] = None):
        """Run all tests."""
        print(f"\n{Fore.MAGENTA}{'='*60}")
        print(f"{Fore.MAGENTA}🚀 TRANSLATION & EMBEDDING SYSTEM TEST SUITE")
        print(f"{Fore.MAGENTA}{'='*60}{Style.RESET_ALL}")

        # Use provided study ID or fetch one
        if not study_id:
            self._print_info("No study ID provided, fetching recent study...")
            studies = self.supabase.table("studies")\
                .select("id, name")\
                .order("created_at", desc=True)\
                .limit(1)\
                .execute()

            if studies.data:
                study_id = studies.data[0]['id']
                self._print_success(f"Using study: {studies.data[0]['name']} ({study_id})")
            else:
                self._print_error("No studies found in database")
                return

        # Run tests
        tests = [
            ("Translation Service", self.test_1_existing_study_translation),
            ("Embedding Generation", self.test_2_embedding_generation),
            ("API Endpoint", self.test_3_api_endpoint),
            ("Lazy Loading", self.test_4_lazy_loading_simulation),
        ]

        results = []
        for name, test_func in tests:
            try:
                result = await test_func(study_id)
                results.append((name, result))
            except Exception as e:
                self._print_error(f"{name} crashed: {e}")
                results.append((name, False))

        # Summary
        self._print_header("TEST SUMMARY")
        passed = sum(1 for _, result in results if result)
        total = len(results)

        for name, result in results:
            if result:
                self._print_success(f"{name}: PASSED")
            else:
                self._print_error(f"{name}: FAILED")

        print(f"\n{Fore.CYAN}Results: {passed}/{total} tests passed{Style.RESET_ALL}")

        if passed == total:
            self._print_success("All tests passed! 🎉")
        else:
            self._print_error(f"{total - passed} test(s) failed")

async def main():
    """Main entry point."""
    # Parse command line arguments
    study_id = None
    if len(sys.argv) > 1:
        study_id = sys.argv[1]
        print(f"Using provided study ID: {study_id}")

    # Run tests
    runner = TestRunner()
    await runner.run_all_tests(study_id)

if __name__ == "__main__":
    # Instructions
    print("\n" + "="*60)
    print("USAGE:")
    print("  python test_translation_embedding_system.py [STUDY_ID]")
    print("\nIf no STUDY_ID is provided, will use the most recent study.")
    print("\nMAKE SURE TO:")
    print("1. Have .env.local configured with Supabase credentials")
    print("2. Start the API server: python api_translation.py")
    print("3. Activate virtual environment: source venv/bin/activate")
    print("="*60)

    asyncio.run(main())
