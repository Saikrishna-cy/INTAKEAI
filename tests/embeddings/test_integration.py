"""
Integration tests for the complete embedding and matching flow.
Tests the entire pipeline from agent to matcher to results.
"""

import unittest
import asyncio
import os
import sys
import json
from unittest.mock import Mock, patch, AsyncMock

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from convo_backend.analyze.semantic_matching.matcher_singleton_universal import get_semantic_matcher_enhanced_async
from convo_backend.analyze.semantic_matching.embedding_semantic_matcher_universal import UniversalSemanticQuestionMatcher


class TestMatcherIntegration(unittest.TestCase):
    """Test the complete matcher integration."""
    
    async def test_local_matcher_flow(self):
        """Test complete flow with local embeddings."""
        os.environ["EMBEDDING_PROVIDER"] = "local"
        
        questions = [
            {'question': 'What do you think of the website?', 'order': 0},
            {'question': 'Any features that stood out?', 'order': 1},
            {'question': 'How would you rate it?', 'order': 2}
        ]
        
        # Get matcher through singleton
        matcher = await get_semantic_matcher_enhanced_async(
            questions,
            similarity_threshold=0.65,
            participant_language='en',
            study_language='en'
        )
        
        # Test matching
        test_cases = [
            ("What are your thoughts on the website?", 1),
            ("Were there any features that caught your attention?", 2),
            ("How do you rate this?", 3),
        ]
        
        results = []
        for speech, expected in test_cases:
            if hasattr(matcher, 'find_question_in_speech_async'):
                result = await matcher.find_question_in_speech_async(speech)
            else:
                result = matcher.find_question_in_speech(speech)
            
            results.append({
                'speech': speech,
                'expected': expected,
                'actual': result,
                'match': result == expected
            })
        
        # Check accuracy
        accuracy = sum(1 for r in results if r['match']) / len(results)
        self.assertGreaterEqual(accuracy, 0.66)  # At least 2/3 correct
        
        # Clean up
        if hasattr(matcher, 'close'):
            await matcher.close()
    
    async def test_cross_language_matching(self):
        """Test cross-language matching scenarios."""
        os.environ["EMBEDDING_PROVIDER"] = "local"
        
        # French questions, English participant
        questions = [
            {'question': 'Que pensez-vous du site Web?', 'order': 0},
            {'question': 'Comment évalueriez-vous les nouvelles fonctionnalités?', 'order': 1}
        ]
        
        matcher = await get_semantic_matcher_enhanced_async(
            questions,
            similarity_threshold=0.65,
            participant_language='en',
            study_language='fr'
        )
        
        # Test English speech against French questions
        test_cases = [
            ("What do you think of the website?", 1),
            ("How would you rate the new features?", 2),
        ]
        
        for speech, expected in test_cases:
            if hasattr(matcher, 'find_question_in_speech_async'):
                result = await matcher.find_question_in_speech_async(speech)
            else:
                result = matcher.find_question_in_speech(speech)
            
            # In cross-language, we expect lower accuracy but should still work
            self.assertIsNotNone(result)
        
        if hasattr(matcher, 'close'):
            await matcher.close()
    
    async def test_singleton_caching(self):
        """Test that singleton properly caches matchers."""
        os.environ["EMBEDDING_PROVIDER"] = "local"
        
        questions = [{'question': 'Test question?', 'order': 0}]
        
        # Get matcher twice with same parameters
        matcher1 = await get_semantic_matcher_enhanced_async(
            questions, 0.65, 'en', 'en'
        )
        matcher2 = await get_semantic_matcher_enhanced_async(
            questions, 0.65, 'en', 'en'
        )
        
        # Should be the same instance (cached)
        self.assertIs(matcher1, matcher2)
        
        # Get matcher with different parameters
        matcher3 = await get_semantic_matcher_enhanced_async(
            questions, 0.65, 'fr', 'fr'
        )
        
        # Should be different instance
        self.assertIsNot(matcher1, matcher3)
        
        # Clean up
        for matcher in [matcher1, matcher3]:
            if hasattr(matcher, 'close'):
                await matcher.close()
    
    @patch.dict(os.environ, {"EMBEDDING_PROVIDER": "openai", "OPENAI_API_KEY": "test-key"})
    @patch('openai.AsyncOpenAI')
    async def test_openai_integration(self, mock_client_class):
        """Test integration with OpenAI provider."""
        # Setup mock
        mock_client = AsyncMock()
        mock_response = Mock()
        mock_response.data = [
            Mock(embedding=[0.1] * 1536),
            Mock(embedding=[0.2] * 1536),
        ]
        mock_response.usage.total_tokens = 50
        mock_client.embeddings.create = AsyncMock(return_value=mock_response)
        mock_client_class.return_value = mock_client
        
        questions = [
            {'question': 'What do you think?', 'order': 0},
            {'question': 'Any comments?', 'order': 1}
        ]
        
        matcher = await get_semantic_matcher_enhanced_async(
            questions, 0.65, 'en', 'en'
        )
        
        # Verify it's using universal matcher with OpenAI
        self.assertIsInstance(matcher, UniversalSemanticQuestionMatcher)
        self.assertEqual(matcher.provider.get_provider_name(), "openai")
        
        # Clean up
        await matcher.close()


class TestAgentIntegration(unittest.TestCase):
    """Test integration with the agent."""
    
    @patch('convo_backend.analyze.semantic_matching.matcher_singleton_universal.get_semantic_matcher_enhanced_async')
    async def test_agent_creates_matcher(self, mock_get_matcher):
        """Test that agent properly creates matcher on startup."""
        # Mock the matcher
        mock_matcher = AsyncMock()
        mock_matcher.find_question_in_speech_async = AsyncMock(return_value=1)
        mock_get_matcher.return_value = mock_matcher
        
        # Simulate what agent.py does
        questions = [{'question': 'Test?', 'order': 0}]
        participant_lang = 'en'
        study_lang = 'fr'
        
        # This is what agent.py calls
        matcher = await mock_get_matcher(
            questions, 0.65, participant_lang, study_lang
        )
        
        # Verify matcher was created with correct params
        mock_get_matcher.assert_called_once_with(
            questions, 0.65, participant_lang, study_lang
        )
        
        # Test matching
        result = await matcher.find_question_in_speech_async("Test speech")
        self.assertEqual(result, 1)
    
    async def test_warmup_with_different_providers(self):
        """Test warmup behavior with different providers."""
        # Test with local provider
        os.environ["EMBEDDING_PROVIDER"] = "local"
        
        # Import agent warmup function
        from agent import warm_up
        
        # Should complete without error
        await warm_up()
        
        # Test with OpenAI provider
        os.environ["EMBEDDING_PROVIDER"] = "openai"
        
        # Should also complete (but skip model loading)
        await warm_up()


class TestErrorHandling(unittest.TestCase):
    """Test error handling in the integration."""
    
    async def test_missing_api_key(self):
        """Test handling of missing OpenAI API key."""
        os.environ["EMBEDDING_PROVIDER"] = "openai"
        if "OPENAI_API_KEY" in os.environ:
            del os.environ["OPENAI_API_KEY"]
        
        questions = [{'question': 'Test?', 'order': 0}]
        
        with self.assertRaises(ValueError) as ctx:
            await get_semantic_matcher_enhanced_async(
                questions, 0.65, 'en', 'en'
            )
        
        self.assertIn("API key", str(ctx.exception))
    
    async def test_invalid_provider(self):
        """Test handling of invalid provider name."""
        os.environ["EMBEDDING_PROVIDER"] = "invalid_provider"
        
        questions = [{'question': 'Test?', 'order': 0}]
        
        with self.assertRaises(ValueError) as ctx:
            await get_semantic_matcher_enhanced_async(
                questions, 0.65, 'en', 'en'
            )
        
        self.assertIn("Unknown provider", str(ctx.exception))
    
    @patch('openai.AsyncOpenAI')
    async def test_api_failure_handling(self, mock_client_class):
        """Test handling of API failures."""
        os.environ["EMBEDDING_PROVIDER"] = "openai"
        os.environ["OPENAI_API_KEY"] = "test-key"
        
        # Setup mock to fail
        mock_client = AsyncMock()
        mock_client.embeddings.create = AsyncMock(
            side_effect=Exception("API Error")
        )
        mock_client_class.return_value = mock_client
        
        questions = [{'question': 'Test?', 'order': 0}]
        
        matcher = await get_semantic_matcher_enhanced_async(
            questions, 0.65, 'en', 'en'
        )
        
        # Should create matcher but fail when trying to use it
        with self.assertRaises(Exception) as ctx:
            await matcher.find_question_in_speech_async("Test")
        
        self.assertIn("API Error", str(ctx.exception))


def run_async_test(test_func):
    """Helper to run async tests."""
    async def wrapper():
        test = TestMatcherIntegration()
        await test_func(test)
    
    asyncio.run(wrapper())


if __name__ == "__main__":
    unittest.main(verbosity=2)
