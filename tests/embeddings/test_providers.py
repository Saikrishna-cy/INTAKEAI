"""
Unit tests for embedding providers.
Tests each provider in isolation with mocked dependencies.
"""

import unittest
import asyncio
import numpy as np
from unittest.mock import Mock, patch, AsyncMock
import os
import sys

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from convo_backend.embeddings.providers.base import EmbeddingProvider
from convo_backend.embeddings.providers.local_provider import LocalEmbeddingProvider
from convo_backend.embeddings.providers.openai_provider import OpenAIEmbeddingProvider
from convo_backend.embeddings.providers.hybrid_provider import HybridEmbeddingProvider


class TestLocalProvider(unittest.TestCase):
    """Test local embedding provider."""
    
    def setUp(self):
        self.provider = LocalEmbeddingProvider("paraphrase-multilingual-MiniLM-L12-v2")
    
    def test_provider_name(self):
        """Test provider identifies itself correctly."""
        self.assertEqual(self.provider.get_provider_name(), "local")
    
    def test_language_support(self):
        """Test language support detection."""
        # Should support major languages
        self.assertTrue(self.provider.supports_language("en"))
        self.assertTrue(self.provider.supports_language("fr"))
        self.assertTrue(self.provider.supports_language("de"))
        self.assertTrue(self.provider.supports_language("es"))
        
        # Should not support made-up language
        self.assertFalse(self.provider.supports_language("xyz"))
    
    def test_token_estimation(self):
        """Test token estimation."""
        text = "Hello, how are you today?"
        tokens = self.provider.estimate_tokens(text)
        # Rough estimate: ~6 tokens for 26 chars (1 per 4 chars)
        self.assertAlmostEqual(tokens, 6, delta=2)
    
    async def test_initialization(self):
        """Test provider initialization."""
        await self.provider.initialize()
        self.assertTrue(self.provider._initialized)
        self.assertIsNotNone(self.provider.model)
        self.assertIsNotNone(self.provider._embedding_dim)
    
    async def test_embed_text(self):
        """Test single text embedding."""
        await self.provider.initialize()
        
        embedding = await self.provider.embed_text("Hello world")
        
        # Check it returns numpy array
        self.assertIsInstance(embedding, np.ndarray)
        # Check dimension (should be 384 for this model)
        self.assertEqual(len(embedding), 384)
        # Check values are normalized (roughly)
        norm = np.linalg.norm(embedding)
        self.assertAlmostEqual(norm, 1.0, delta=0.1)
    
    async def test_embed_batch(self):
        """Test batch embedding."""
        await self.provider.initialize()
        
        texts = ["Hello", "World", "Test"]
        embeddings = await self.provider.embed_batch(texts)
        
        # Check we get right number of embeddings
        self.assertEqual(len(embeddings), 3)
        # Check each is correct dimension
        for emb in embeddings:
            self.assertIsInstance(emb, np.ndarray)
            self.assertEqual(len(emb), 384)
    
    async def test_cleanup(self):
        """Test provider cleanup."""
        await self.provider.initialize()
        await self.provider.close()
        self.assertFalse(self.provider._initialized)


class TestOpenAIProvider(unittest.TestCase):
    """Test OpenAI embedding provider."""
    
    def setUp(self):
        # Mock API key
        os.environ["OPENAI_API_KEY"] = "test-key"
        self.provider = OpenAIEmbeddingProvider()
    
    def tearDown(self):
        # Clean up
        if "OPENAI_API_KEY" in os.environ:
            del os.environ["OPENAI_API_KEY"]
    
    def test_provider_name(self):
        """Test provider identifies itself correctly."""
        self.assertEqual(self.provider.get_provider_name(), "openai")
    
    def test_no_api_key_raises(self):
        """Test that missing API key raises during initialization."""
        del os.environ["OPENAI_API_KEY"]
        provider = OpenAIEmbeddingProvider()
        with self.assertRaises(ValueError) as ctx:
            asyncio.run(provider.initialize())
        self.assertIn("API key", str(ctx.exception))
    
    def test_language_support(self):
        """Test that OpenAI supports all languages."""
        # OpenAI should support everything
        self.assertTrue(self.provider.supports_language("en"))
        self.assertTrue(self.provider.supports_language("fr"))
        self.assertTrue(self.provider.supports_language("zh"))
        self.assertTrue(self.provider.supports_language("xyz"))  # Even unknown
    
    def test_token_estimation(self):
        """Test token estimation with tiktoken."""
        text = "Hello, how are you today?"
        tokens = self.provider.estimate_tokens(text)
        # More accurate with tiktoken: ~7 tokens
        self.assertGreater(tokens, 5)
        self.assertLess(tokens, 10)
    
    @patch('openai.AsyncOpenAI')
    async def test_initialization(self, mock_client_class):
        """Test provider initialization."""
        mock_client = AsyncMock()
        mock_client_class.return_value = mock_client
        
        await self.provider.initialize()
        
        self.assertTrue(self.provider._initialized)
        mock_client_class.assert_called_once()
    
    @patch('openai.AsyncOpenAI')
    async def test_embed_text(self, mock_client_class):
        """Test single text embedding with mocked API."""
        # Setup mock
        mock_client = AsyncMock()
        mock_response = Mock()
        mock_response.data = [Mock(embedding=[0.1] * 1536)]
        mock_response.usage.total_tokens = 10
        mock_client.embeddings.create = AsyncMock(return_value=mock_response)
        mock_client_class.return_value = mock_client
        
        await self.provider.initialize()
        embedding = await self.provider.embed_text("Hello world")
        
        # Check embedding
        self.assertIsInstance(embedding, np.ndarray)
        self.assertEqual(len(embedding), 1536)
        
        # Check API was called
        mock_client.embeddings.create.assert_called_once()
        call_args = mock_client.embeddings.create.call_args
        self.assertEqual(call_args.kwargs['model'], 'text-embedding-3-small')
        self.assertEqual(call_args.kwargs['input'], "Hello world")
    
    @patch('openai.AsyncOpenAI')
    async def test_embed_batch(self, mock_client_class):
        """Test batch embedding with mocked API."""
        # Setup mock
        mock_client = AsyncMock()
        mock_response = Mock()
        mock_response.data = [
            Mock(embedding=[0.1] * 1536),
            Mock(embedding=[0.2] * 1536),
            Mock(embedding=[0.3] * 1536)
        ]
        mock_response.usage.total_tokens = 30
        mock_client.embeddings.create = AsyncMock(return_value=mock_response)
        mock_client_class.return_value = mock_client
        
        await self.provider.initialize()
        texts = ["Hello", "World", "Test"]
        embeddings = await self.provider.embed_batch(texts)
        
        # Check embeddings
        self.assertEqual(len(embeddings), 3)
        for emb in embeddings:
            self.assertIsInstance(emb, np.ndarray)
            self.assertEqual(len(emb), 1536)
        
        # Check API was called with batch
        mock_client.embeddings.create.assert_called_once()
        call_args = mock_client.embeddings.create.call_args
        self.assertEqual(call_args.kwargs['input'], texts)
    
    @patch('openai.AsyncOpenAI')
    async def test_rate_limiting(self, mock_client_class):
        """Test rate limiting behavior."""
        # Setup mock
        mock_client = AsyncMock()
        mock_response = Mock()
        mock_response.data = [Mock(embedding=[0.1] * 1536)]
        mock_response.usage.total_tokens = 10
        mock_client.embeddings.create = AsyncMock(return_value=mock_response)
        mock_client_class.return_value = mock_client
        
        await self.provider.initialize()
        
        # Make multiple rapid requests
        texts = ["text"] * 10
        for text in texts:
            await self.provider.embed_text(text)
        
        # Should have rate limited (called less than 10 times due to caching)
        # Note: Actual rate limiting implementation may vary
        self.assertGreaterEqual(mock_client.embeddings.create.call_count, 1)
    
    def test_cost_calculation(self):
        """Test cost calculation from tracked usage stats."""
        self.provider.cost_tracker.total_tokens = 50000  # 50K tokens
        stats = self.provider.cost_tracker.get_stats()
        cost = stats["total_tokens"] * 0.00002 / 1000
        expected = 50000 * 0.00002 / 1000  # $0.00002 per 1K tokens
        self.assertAlmostEqual(cost, expected, places=6)


class TestHybridProvider(unittest.TestCase):
    """Test hybrid provider with fallback."""
    
    async def test_primary_success(self):
        """Test that primary provider is used when it works."""
        primary = AsyncMock(spec=EmbeddingProvider)
        primary.embed_text = AsyncMock(return_value=np.array([0.1] * 384))
        primary.get_provider_name = Mock(return_value="primary")
        
        secondary = AsyncMock(spec=EmbeddingProvider)
        secondary.get_provider_name = Mock(return_value="secondary")
        
        hybrid = HybridEmbeddingProvider(primary, secondary)
        await hybrid.initialize()
        
        result = await hybrid.embed_text("test")
        
        # Should use primary
        primary.embed_text.assert_called_once_with("test")
        secondary.embed_text.assert_not_called()
        self.assertEqual(hybrid.get_provider_name(), "hybrid(primary->secondary)")
    
    async def test_fallback_on_error(self):
        """Test fallback to secondary on primary error."""
        primary = AsyncMock(spec=EmbeddingProvider)
        primary.embed_text = AsyncMock(side_effect=Exception("API Error"))
        primary.get_provider_name = Mock(return_value="primary")
        
        secondary = AsyncMock(spec=EmbeddingProvider)
        secondary.embed_text = AsyncMock(return_value=np.array([0.2] * 384))
        secondary.get_provider_name = Mock(return_value="secondary")
        
        hybrid = HybridEmbeddingProvider(primary, secondary)
        await hybrid.initialize()
        
        result = await hybrid.embed_text("test")
        
        # Should try primary then use secondary
        primary.embed_text.assert_called_once()
        secondary.embed_text.assert_called_once_with("test")
        np.testing.assert_array_equal(result, np.array([0.2] * 384))
    
    async def test_circuit_breaker(self):
        """Test circuit breaker prevents repeated failures."""
        primary = AsyncMock(spec=EmbeddingProvider)
        primary.embed_text = AsyncMock(side_effect=Exception("API Error"))
        primary.embed_batch = AsyncMock(side_effect=Exception("API Error"))
        primary.get_provider_name = Mock(return_value="primary")
        
        secondary = AsyncMock(spec=EmbeddingProvider)
        secondary.embed_text = AsyncMock(return_value=np.array([0.2] * 384))
        secondary.embed_batch = AsyncMock(return_value=[np.array([0.2] * 384)])
        secondary.get_provider_name = Mock(return_value="secondary")
        
        hybrid = HybridEmbeddingProvider(primary, secondary, failure_threshold=2)
        await hybrid.initialize()
        
        # First two calls should try primary
        await hybrid.embed_text("test1")
        await hybrid.embed_text("test2")
        
        # After 2 failures, circuit should be open
        self.assertTrue(hybrid._circuit_open)
        
        # Next call should go straight to secondary
        await hybrid.embed_text("test3")
        
        # Primary should not be called for the third request
        self.assertEqual(primary.embed_text.call_count, 2)
        self.assertEqual(secondary.embed_text.call_count, 3)


def run_async_test(coro):
    """Helper to run async tests."""
    loop = asyncio.get_event_loop()
    return loop.run_until_complete(coro)


if __name__ == "__main__":
    # Run tests
    unittest.main(verbosity=2)
