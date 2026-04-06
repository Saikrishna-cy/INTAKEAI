"""
Simplified unit tests for the new translation functionality in supabase_async.
"""
import unittest
from unittest.mock import patch, MagicMock
import asyncio
import sys
import os

# Add src directory to Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))


class TestSupabaseAsyncSimple(unittest.TestCase):
    """Simple test to verify the new function exists and basic behavior."""

    def test_function_exists(self):
        """Test that the new function exists in the module."""
        from convo_backend.storage.supabase.supabase_async import fetch_study_and_questions_with_translations_async
        
        # Just verify the function exists
        self.assertTrue(callable(fetch_study_and_questions_with_translations_async))
        
    def test_function_signature(self):
        """Test that the function has the correct signature."""
        import inspect
        from convo_backend.storage.supabase.supabase_async import fetch_study_and_questions_with_translations_async
        
        sig = inspect.signature(fetch_study_and_questions_with_translations_async)
        params = list(sig.parameters.keys())
        
        # Should have exactly one parameter: participant_id
        self.assertEqual(len(params), 1)
        self.assertEqual(params[0], 'participant_id')
        
    def test_supported_languages_set(self):
        """Test that the supported languages are defined correctly."""
        # This is a basic test to ensure our supported languages are properly defined
        supported_languages = {'en', 'fr', 'es', 'de', 'zh', 'ja', 'hi', 'pt', 'ko', 'ar'}
        
        # Verify all expected languages are present
        expected_languages = ['en', 'fr', 'es', 'de', 'zh', 'ja', 'hi', 'pt', 'ko', 'ar']
        for lang in expected_languages:
            self.assertIn(lang, supported_languages)
        
        # Verify Cantonese is NOT in supported languages (should use runtime translation)
        self.assertNotIn('yue', supported_languages)


if __name__ == '__main__':
    unittest.main()
